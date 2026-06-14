# Evidence Map

This folder contains the command outputs, client logs, CloudWatch logs, teardown proof, and AWS Console screenshots from the MCP-on-ECS-Fargate test.

## Final Result Summary

```json
{
  "http_status_counts": {
    "200": 141
  },
  "unique_task_ids": [
    "eb83d8d37aa448758abe33e410d17864",
    "8454af6040484b64b252adf5d0448fff"
  ],
  "max_state_size": 70,
  "session_not_found_count": 0,
  "error_rows": 0,
  "session_complete": true
}
```

## Key Evidence Files

| File | What it proves |
| --- | --- |
| `01-deploy-infra.txt` | CloudFormation infrastructure stack deployed. |
| `02-infra-outputs.txt` | ALB DNS, ECR URI, Redis endpoint, target group, subnet, and security group outputs. |
| `08-health.json` | Live health endpoint returned `session_store: redis`. |
| `10-client-smoke.jsonl` | Initial MCP client smoke test succeeded. |
| `12-client-during-force-deploy.jsonl` | Redis-only attempt still failed with transport-level `Session not found`. |
| `14-force-deploy-stable.json` | ECS force deployment completed. |
| `18-service-stateless-stable.json` | ECS service stable on task definition revision 2. |
| `20-client-stateless-smoke.jsonl` | Stateless transport plus Redis smoke test succeeded. |
| `21-client-stateless-force-deploy.jsonl` | Final successful test during force deployment. |
| `25-stateless-client-summary.json` | Parsed final result: all 200s, two task IDs, zero session errors. |
| `26-running-tasks.txt` | Running ECS tasks after force deployment. |
| `27-target-health.txt` | ALB target group healthy after deployment. |
| `28-cloudwatch-tail.txt` | CloudWatch logs from ECS tasks. |
| `29-final-health.json` | Final health endpoint after successful run. |
| `31-teardown.txt` | Teardown completed after ECR cleanup. |
| `32-verify-ecs-deleted.txt` | Verification that `mcp-ecs` stack no longer exists. |
| `33-verify-infra-deleted.txt` | Verification that `mcp-infrastructure` stack no longer exists. |

## Screenshot Index

| Screenshot | Description |
| --- | --- |
| `screenshots/01-ecr-image-initial.png` | Initial `redis` image pushed to ECR. |
| `screenshots/02-task-definition-revision-1.png` | ECS task definition revision 1. |
| `screenshots/03-ecs-service-healthy-revision-1.png` | ECS service healthy before deployment test. |
| `screenshots/04-ecs-task-logs.png` | ECS task logs in the console. |
| `screenshots/05-force-new-deployment-menu.png` | AWS Console action used to force a new deployment. |
| `screenshots/06-deployment-in-progress-pending-task.png` | ECS deployment in progress with pending replacement task. |
| `screenshots/07-deployment-in-progress-three-running.png` | ECS rolling deployment temporarily running extra task. |
| `screenshots/08-target-group-draining-target.png` | ALB target group showing one draining target and healthy replacements. |
| `screenshots/09-ecr-two-images-after-rebuild.png` | ECR after rebuilding and pushing the updated image. |
| `screenshots/10-stateless-deployment-in-progress.png` | Revision 2 deployment in progress. |
| `screenshots/11-stateless-deployment-success.png` | Revision 2 deployment completed successfully. |
| `screenshots/12-cloudformation-delete-progress.png` | CloudFormation teardown in progress. |

## Privacy Note

Some screenshots include AWS account identifiers and usernames. Keep this repository private unless you are comfortable publishing those values.
