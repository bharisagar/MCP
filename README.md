# Stateful MCP Servers on ECS Fargate

This repository is an end-to-end practical test of a production question:

**Can a stateful MCP server survive ECS Fargate force deployments?**

The final answer from the live test is:

**Yes, but Redis-backed tool state alone is not enough. The MCP Streamable HTTP transport session registry must also stop depending on one container's memory. In this implementation we use stateless Streamable HTTP plus Redis-backed logical session state.**

This project was based on the experiment from:

https://github.com/AvinashDalvi89/stateful-mcp-on-ecs-fargate-example

We extended it, deployed it on AWS, reproduced the problem, fixed it, force deployed again, captured AWS Console evidence, and then tore the resources down.

## The Problem

ECS Fargate tasks are disposable. During a force deployment or rolling deployment:

1. ECS starts new replacement tasks.
2. The new tasks register with the ALB target group.
3. Old tasks are deregistered and enter draining.
4. ECS sends `SIGTERM` to old containers.
5. Old container memory disappears.

If an MCP server keeps session data only in process memory, the session can break when the client is routed to a new task.

ALB sticky sessions can delay this problem, but they do not solve it. When a target is draining, unhealthy, or removed, the ALB can route the client to a different task.

## What We Tested

The original experiment used:

- FastMCP server on ECS Fargate.
- Streamable HTTP endpoint at `/mcp`.
- ALB with sticky sessions.
- ECS rolling deployment.
- In-memory session store.
- A client that repeatedly calls MCP tools.

We added:

- ElastiCache Redis.
- Redis-backed MCP tool state.
- Health endpoint proof showing the active session backend.
- Stateless Streamable HTTP mode.
- Client-generated logical `Mcp-Session-Id`.
- Evidence capture from AWS Console, CloudWatch, ECS, ALB, and test-client logs.

## Key Discovery

The first Redis attempt still failed.

Redis moved our application/tool state out of the task, but FastMCP's stateful Streamable HTTP transport still kept active MCP transport sessions in process memory. When traffic moved to a new ECS task, the new task did not recognize the old `Mcp-Session-Id` and returned:

```text
Session not found
```

That error happened before our tool handler ran, which means Redis-backed tool state was necessary but not sufficient.

The working solution was:

```text
MCP_STATELESS_HTTP=true
+ Redis-backed logical session state
+ client-provided Mcp-Session-Id
```

## Final Architecture

```text
Client
  -> Application Load Balancer
  -> ECS Fargate service
       -> Task A: FastMCP server
       -> Task B: FastMCP server
  -> ElastiCache Redis
```

Redis is outside the Fargate task. This is important.

Do not run Redis as a sidecar inside the same Fargate task for this use case. A sidecar Redis container dies with the task and does not solve deployment replacement.

## Final Result

During the successful force-deployment test:

```json
{
  "http_status_counts": {
    "200": 141
  },
  "unique_task_ids": [
    "eb83d8d37aa448758abe33e410d17864",
    "8454af6040484b64b252adf5d0448fff"
  ],
  "first_task_id": "eb83d8d37aa448758abe33e410d17864",
  "last_task_id": "8454af6040484b64b252adf5d0448fff",
  "max_state_size": 70,
  "session_not_found_count": 0,
  "error_rows": 0,
  "session_complete": true
}
```

This proves:

- The client crossed from one ECS task to another.
- The session continued after task replacement.
- Redis state accumulated up to 70 keys.
- Every MCP request returned HTTP `200`.
- There were zero `Session not found` errors.
- The session completed during ECS deployment replacement.

## What Changed In The Code

### Redis And Memory Session Stores

`src/session_store.py` now contains:

- `SessionStore`: common interface.
- `InMemorySessionStore`: local/demo backend.
- `RedisSessionStore`: shared backend for ECS tasks.
- `create_session_store()`: selects backend from environment.

Backend selection:

```text
REDIS_URL set     -> RedisSessionStore
REDIS_URL missing -> InMemorySessionStore
```

### Stateless Streamable HTTP

`src/server.py` reads:

```text
MCP_STATELESS_HTTP=true
```

When enabled, FastMCP starts with:

```python
mcp.http_app(stateless_http=True)
```

This avoids depending on a per-task in-memory Streamable HTTP transport session registry.

### Logical MCP Session ID

In stateless mode, the server does not issue a transport session ID. The test client generates a stable logical session ID:

```text
client-<uuid>
```

It sends this value on every tool call:

```text
Mcp-Session-Id: client-...
```

FastMCP exposes that header through `ctx.session_id`, and our tools use it as the Redis key.

### Lazy Session Creation

`set_session_value()` creates the logical Redis session on first write if the key does not exist.

`get_session_state()` still fails for a never-seen session, which keeps reads honest.

### Health Endpoint

`/health` now returns the active backend:

```json
{
  "status": "healthy",
  "active_sessions": 0,
  "session_store": "redis"
}
```

## AWS Infrastructure

`sam/infrastructure.yaml` creates:

- VPC
- Public subnets
- Private subnets
- NAT gateway
- Application Load Balancer
- ALB target group
- ALB sticky sessions
- ECR repository
- CloudWatch log groups
- ElastiCache Redis
- Redis security group allowing inbound traffic only from ECS tasks

`sam/ecs.yaml` creates:

- ECS cluster
- ECS task execution role
- Fargate task definition
- ECS service
- ALB service attachment

The container receives:

```text
REDIS_URL=redis://<elasticache-endpoint>:6379/0
SESSION_TTL_SECONDS=86400
MCP_STATELESS_HTTP=true
```

## Repository Layout

```text
.
├── Dockerfile
├── Makefile
├── README.md
├── evidence/
│   ├── README.md
│   ├── screenshots/
│   ├── 08-health.json
│   ├── 12-client-during-force-deploy.jsonl
│   ├── 21-client-stateless-force-deploy.jsonl
│   ├── 25-stateless-client-summary.json
│   └── 28-cloudwatch-tail.txt
├── sam/
│   ├── infrastructure.yaml
│   └── ecs.yaml
├── src/
│   ├── server.py
│   ├── session_store.py
│   ├── tools.py
│   ├── health.py
│   └── shutdown.py
└── test_client/
    └── test_client.py
```

## Prerequisites

- AWS CLI configured with permissions for ECS, ECR, CloudFormation, EC2, ELB, CloudWatch Logs, IAM, and ElastiCache.
- Docker Desktop or Docker Engine.
- Python 3.12+.
- AWS region used in this test: `ap-south-1`.

SAM is optional. The Makefile uses `sam deploy`, but this test was also run with direct `aws cloudformation deploy`.

## Deploy

### 1. Deploy Infrastructure

```bash
make deploy-infra
```

AWS CLI equivalent:

```bash
aws cloudformation deploy \
  --region ap-south-1 \
  --template-file sam/infrastructure.yaml \
  --stack-name mcp-infrastructure \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \
  --no-fail-on-empty-changeset
```

### 2. Build And Push Image

```bash
make build IMAGE_TAG=redis
```

### 3. Deploy ECS

```bash
make deploy-ecs IMAGE_TAG=redis
```

### 4. Verify Health

```bash
curl http://<ALB_DNS_NAME>/health
```

Expected:

```json
{
  "status": "healthy",
  "session_store": "redis"
}
```

## Run The Force Deployment Test

Start the client:

```bash
python test_client/test_client.py \
  --endpoint http://<ALB_DNS_NAME>/mcp \
  --calls 70 \
  --delay 2
```

While the client is running, force a new ECS deployment:

```bash
aws ecs update-service \
  --region ap-south-1 \
  --cluster mcp-fargate-cluster \
  --service mcp-fargate-service \
  --force-new-deployment
```

Wait for service stability:

```bash
aws ecs wait services-stable \
  --region ap-south-1 \
  --cluster mcp-fargate-cluster \
  --services mcp-fargate-service
```

Then inspect:

```text
evidence/21-client-stateless-force-deploy.jsonl
evidence/25-stateless-client-summary.json
```

## Evidence

Evidence is included in `evidence/`.

Important files:

- `08-health.json`: live `/health` endpoint showing Redis mode.
- `12-client-during-force-deploy.jsonl`: Redis-only attempt that still hit transport-level session failure.
- `21-client-stateless-force-deploy.jsonl`: final successful stateless+Redis run.
- `25-stateless-client-summary.json`: parsed success summary.
- `28-cloudwatch-tail.txt`: ECS task logs from CloudWatch.
- `screenshots/`: AWS Console screenshots.

See `evidence/README.md` for a detailed evidence map.

## AWS Console Evidence Captured

The screenshots show:

- ECR image pushed.
- ECS task definition revision.
- ECS service healthy before deployment test.
- ECS logs from task.
- Force new deployment menu.
- Deployment in progress.
- ALB target group draining old target.
- ECR image after rebuild.
- Revision 2 deployment in progress.
- Revision 2 deployment success.
- CloudFormation teardown in progress.

Click any screenshot below to open the full-size evidence image.

### 1. ECR image pushed

[![ECR repository with initial Redis image](evidence/screenshots/01-ecr-image-initial.png)](evidence/screenshots/01-ecr-image-initial.png)

This proves the container image was pushed to Amazon ECR before ECS deployment.

### 2. ECS task definition revision 1

[![ECS task definition revision 1](evidence/screenshots/02-task-definition-revision-1.png)](evidence/screenshots/02-task-definition-revision-1.png)

This proves the Fargate task definition was created and active.

### 3. ECS service healthy before deployment

[![ECS service healthy on revision 1](evidence/screenshots/03-ecs-service-healthy-revision-1.png)](evidence/screenshots/03-ecs-service-healthy-revision-1.png)

This proves the ECS service was running and healthy before forcing a new deployment.

### 4. ECS task logs

[![ECS task logs showing application startup and health checks](evidence/screenshots/04-ecs-task-logs.png)](evidence/screenshots/04-ecs-task-logs.png)

This proves the FastMCP container started successfully and was receiving ALB health checks.

### 5. Force new deployment action

[![ECS force new deployment menu](evidence/screenshots/05-force-new-deployment-menu.png)](evidence/screenshots/05-force-new-deployment-menu.png)

This proves the deployment replacement test was triggered from the ECS console.

### 6. Deployment in progress with pending task

[![ECS deployment in progress with one pending task](evidence/screenshots/06-deployment-in-progress-pending-task.png)](evidence/screenshots/06-deployment-in-progress-pending-task.png)

This proves ECS started a replacement task while the service was still serving traffic.

### 7. Deployment in progress with three running tasks

[![ECS deployment in progress with three running tasks](evidence/screenshots/07-deployment-in-progress-three-running.png)](evidence/screenshots/07-deployment-in-progress-three-running.png)

This proves old and new tasks overlapped during the rolling deployment.

### 8. Target group draining old task

[![ALB target group with old target draining](evidence/screenshots/08-target-group-draining-target.png)](evidence/screenshots/08-target-group-draining-target.png)

This proves the old Fargate task entered draining while new healthy targets were available.

### 9. ECR images after rebuild

[![ECR repository with two images after rebuild](evidence/screenshots/09-ecr-two-images-after-rebuild.png)](evidence/screenshots/09-ecr-two-images-after-rebuild.png)

This proves a second image was pushed for the stateless HTTP fix.

### 10. Stateless deployment in progress

[![Stateless deployment in progress on revision 2](evidence/screenshots/10-stateless-deployment-in-progress.png)](evidence/screenshots/10-stateless-deployment-in-progress.png)

This proves the fixed revision was rolled out through ECS.

### 11. Stateless deployment success

[![Stateless deployment success with two healthy targets](evidence/screenshots/11-stateless-deployment-success.png)](evidence/screenshots/11-stateless-deployment-success.png)

This proves the final ECS deployment reached success with healthy targets.

### 12. CloudFormation teardown

[![CloudFormation stack delete in progress](evidence/screenshots/12-cloudformation-delete-progress.png)](evidence/screenshots/12-cloudformation-delete-progress.png)

This proves the test resources were cleaned up after evidence capture.

## Teardown

Delete ECS first:

```bash
aws cloudformation delete-stack \
  --region ap-south-1 \
  --stack-name mcp-ecs
```

Then delete infrastructure:

```bash
aws cloudformation delete-stack \
  --region ap-south-1 \
  --stack-name mcp-infrastructure
```

If CloudFormation cannot delete ECR because images still exist:

```bash
aws ecr list-images \
  --region ap-south-1 \
  --repository-name mcp-fargate-server

aws ecr batch-delete-image \
  --region ap-south-1 \
  --repository-name mcp-fargate-server \
  --image-ids imageDigest=<digest>
```

In the captured test run, teardown completed after deleting the remaining ECR images.

## Production Notes

- Use ElastiCache with Multi-AZ or MemoryDB for stronger production durability.
- Enable encryption in transit and Redis authentication for production.
- Put Redis in private subnets.
- Allow Redis inbound traffic only from the ECS task security group.
- Do not rely on ALB sticky sessions as your durability layer.
- Keep MCP tool operations idempotent where possible.
- For server-sent event resumability, consider external event storage as a separate concern.

## Main Lesson

For MCP on ECS Fargate, there are two different kinds of state:

1. Application/tool state.
2. MCP transport/session-manager state.

Moving only application state to Redis can still fail if the transport session manager is stateful and in memory.

This repository demonstrates a practical ECS-safe pattern:

```text
stateless Streamable HTTP + external Redis logical session state
```
