# Stateful MCP Server on ECS Fargate

A production experiment to observe what happens to active MCP sessions during ECS rolling deployments. This is **not** a tutorial — it's an instrumented testbed for studying in-memory session state loss, sticky session behavior, and graceful shutdown timing on Fargate.

## What This Does

- Deploys a **stateful FastMCP server** (Python) that holds session context in memory
- Routes traffic through an **ALB with sticky sessions** (`lb_cookie`) to ECS Fargate tasks
- Configures **rolling deployments** so you can trigger task replacement and watch sessions break
- Includes a **test client** that runs long multi-turn MCP sessions and logs every interaction
- Instruments **SIGTERM handling** with a 25s drain period and structured logging
- Sends everything to **CloudWatch** so you can reconstruct the exact failure timeline

## Architecture

```
Internet → ALB (sticky sessions, lb_cookie) → ECS Fargate (private subnets)
                                                ├── Task 1: MCP Server (session state in memory)
                                                └── Task 2: MCP Server (session state in memory)
```

- VPC with public/private subnets across 2 AZs in `ap-south-1`
- ALB in public subnets, ECS tasks in private subnets (NAT gateway for outbound)
- Rolling deployment: 50% min healthy, 200% max
- Target group: 300s deregistration delay, 86400s sticky cookie
- Container: 120s stop timeout, SIGTERM handler with 25s drain

## Prerequisites

- Python 3.12+
- Docker or Podman
- AWS CLI configured with credentials for `ap-south-1`
- AWS SAM CLI (`pip install aws-sam-cli`)

## Project Structure

```
├── src/
│   ├── server.py           # FastAPI + FastMCP entry point
│   ├── session_store.py    # In-memory session state (dict of dicts)
│   ├── tools.py            # MCP tools: set_session_value, get_session_state
│   ├── health.py           # GET /health endpoint with task metadata
│   ├── shutdown.py         # SIGTERM handler (25s drain + logging)
│   └── logging_config.py   # Structured JSON logger for CloudWatch
├── test_client/
│   └── test_client.py      # Cookie-aware multi-turn MCP session driver
├── sam/
│   ├── infrastructure.yaml # VPC, ALB, security groups, ECR, CloudWatch
│   ├── ecs.yaml            # ECS cluster, task definition, service
│   └── samconfig.toml      # SAM deployment configuration
├── Dockerfile              # uv-based Python 3.12 Alpine, PID 1
├── Makefile                # Build and deploy targets
├── requirements.txt        # Runtime dependencies
└── dev-requirements.txt    # Test dependencies (pytest, hypothesis)
```

## Quick Start

### Step 1: Deploy Core Infrastructure

Deploy the VPC, ALB, security groups, ECR repository, and CloudWatch log groups:

```bash
make deploy-infra
```

This creates the `sam/infrastructure.yaml` stack. Note the outputs — they're needed for the ECS deployment.

### Step 2: Build and Push Container Image

Build the MCP server Docker image and push it to ECR:

```bash
make build
```

This builds from the `Dockerfile`, tags the image, and pushes to the ECR repository created in Step 1.

### Step 3: Deploy ECS Resources

Deploy the ECS cluster, task definition, and service:

```bash
make deploy-ecs
```

This creates the `sam/ecs.yaml` stack, wiring in the infrastructure outputs (target group ARN, subnet IDs, security group, log group, image URI).

Or deploy everything in one shot:

```bash
make deploy
```

### Step 4: Run the Test Client

Once the service is up and the ALB health checks pass, run the test client:

```bash
python test_client/test_client.py \
  --endpoint http://mcp-fargate-alb-45496042.ap-south-1.elb.amazonaws.com/mcp \
  --calls 50 \
  --delay 5
```

This establishes a cookie-aware MCP session and makes 50 tool calls with 5s between each. Every call is logged with timestamps, session IDs, and HTTP status codes.

### Step 5: Trigger a Rolling Deployment

While the test client is running, trigger a deployment to observe session disruption:

```bash
# Bump the image version and redeploy
make build
make deploy-ecs
```

Watch the test client logs for:
- **Session cookie changes** — indicates the ALB routed to a different task
- **HTTP 404 responses** — the new task doesn't have the old session state
- **Connection errors** — the old task was terminated mid-request

## Observing the Experiment

### Shutdown Timeline

During a rolling deployment, the layered shutdown sequence looks like:

```
t=0s       ECS starts draining old task (ALB deregistration begins)
t=0-300s   ALB continues routing sticky sessions to draining task
t=300s     Deregistration delay expires, ALB removes target
           ECS sends SIGTERM to container
t=300-325s SIGTERM handler: logs sessions, sleeps 25s, continues serving
t=325s     Process exits gracefully
t=420s     SIGKILL if process hasn't exited (120s stopTimeout)
```

### CloudWatch Logs

Query the MCP server logs to reconstruct the timeline:

```
# Find SIGTERM events
fields @timestamp, event, active_session_count
| filter event = "sigterm_received"
| sort @timestamp desc

# Find tool calls for a specific session
fields @timestamp, session_id, tool_name, task_id
| filter session_id = "your-session-id"
| sort @timestamp asc
```

### Health Check

Verify which task is serving your requests:

```bash
curl http://<ALB_DNS_NAME>/health
```

Returns:
```json
{
  "status": "healthy",
  "task_id": "arn:aws:ecs:ap-south-1:...:task/...",
  "start_time": "2026-04-26T10:00:00.000000",
  "active_sessions": 3
}
```

## MCP Tools

The server exposes two tools over Streamable HTTP at `/mcp`:

- `set_session_value(key, value)` — writes a key-value pair into the current session's in-memory state
- `get_session_state()` — reads back all accumulated state for the current session

## Configuration

Key infrastructure parameters (defined in SAM templates):

| Parameter | Value | Description |
|-----------|-------|-------------|
| Region | ap-south-1 | AWS region |
| VPC CIDR | 10.0.0.0/16 | VPC address space |
| Task CPU | 1024 | 1 vCPU |
| Task Memory | 2048 | 2 GB |
| Stop Timeout | 120s | Time between SIGTERM and SIGKILL |
| Deregistration Delay | 300s | ALB target drain time |
| Sticky Cookie Duration | 86400s | 24 hours |
| Min Healthy Percent | 50% | Rolling deployment minimum |
| Max Percent | 200% | Rolling deployment maximum |
| Log Retention | 7 days | CloudWatch log group retention |

## Teardown

Remove all resources:

```bash
# Delete ECS stack first (depends on infrastructure)
aws cloudformation delete-stack --stack-name mcp-ecs --region ap-south-1

# Then delete infrastructure stack
aws cloudformation delete-stack --stack-name mcp-infrastructure --region ap-south-1
```
