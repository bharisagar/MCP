# Makefile for building and deploying stateful MCP server on ECS Fargate

# --- Configurable variables ---
REGION          ?= ap-south-1
INFRA_STACK     ?= mcp-infrastructure
ECS_STACK       ?= mcp-ecs
IMAGE_TAG       ?= latest
IMAGE_NAME      ?= stateful-mcp-server
SAM_CONFIG      ?= $(CURDIR)/sam/samconfig.toml

# --- Helper: fetch a CloudFormation output value ---
define cfn_output
$(shell aws cloudformation describe-stacks \
	--stack-name $(INFRA_STACK) \
	--region $(REGION) \
	--query "Stacks[0].Outputs[?OutputKey=='$(1)'].OutputValue" \
	--output text 2>/dev/null)
endef

# --- Targets ---

.PHONY: build deploy-infra deploy-ecs deploy destroy-ecs destroy-infra destroy

## Build Docker image, authenticate with ECR, and push
build:
	@echo "==> Resolving ECR repository URI from stack $(INFRA_STACK)..."
	$(eval REPO_URI := $(call cfn_output,EcrRepositoryUri))
	@if [ -z "$(REPO_URI)" ]; then \
		echo "ERROR: Could not resolve ECR repository URI. Is the $(INFRA_STACK) stack deployed?"; \
		exit 1; \
	fi
	@echo "==> Building Docker image $(IMAGE_NAME):$(IMAGE_TAG) for linux/amd64..."
	docker build --platform linux/amd64 -t $(IMAGE_NAME):$(IMAGE_TAG) .
	@echo "==> Tagging image for ECR: $(REPO_URI):$(IMAGE_TAG)..."
	docker tag $(IMAGE_NAME):$(IMAGE_TAG) $(REPO_URI):$(IMAGE_TAG)
	@echo "==> Authenticating with ECR..."
	aws ecr get-login-password --region $(REGION) | \
		docker login --username AWS --password-stdin $(REPO_URI)
	@echo "==> Pushing image to ECR..."
	docker push $(REPO_URI):$(IMAGE_TAG)
	@echo "==> Build and push complete: $(REPO_URI):$(IMAGE_TAG)"

## Deploy sam/infrastructure.yaml (VPC, ALB, ECR, CloudWatch)
deploy-infra:
	@echo "==> Deploying infrastructure stack $(INFRA_STACK)..."
	sam deploy \
		--template-file sam/infrastructure.yaml \
		--stack-name $(INFRA_STACK) \
		--region $(REGION) \
		--capabilities CAPABILITY_IAM \
		--config-file $(SAM_CONFIG) \
		--no-fail-on-empty-changeset
	@echo "==> Infrastructure deployment complete."

## Deploy sam/ecs.yaml (ECS cluster, task definition, service)
## Resolves infrastructure stack outputs and passes them as parameter overrides
deploy-ecs:
	@echo "==> Resolving infrastructure outputs from stack $(INFRA_STACK)..."
	$(eval REPO_URI        := $(call cfn_output,EcrRepositoryUri))
	$(eval TG_ARN          := $(call cfn_output,TargetGroupArn))
	$(eval PRIV_SUBNET_1   := $(call cfn_output,PrivateSubnet1Id))
	$(eval PRIV_SUBNET_2   := $(call cfn_output,PrivateSubnet2Id))
	$(eval TASK_SG         := $(call cfn_output,TaskSecurityGroupId))
	$(eval LOG_GROUP       := $(call cfn_output,McpServerLogGroupName))
	$(eval REDIS_HOST      := $(call cfn_output,RedisEndpointAddress))
	$(eval REDIS_PORT      := $(call cfn_output,RedisEndpointPort))
	@if [ -z "$(TG_ARN)" ]; then \
		echo "ERROR: Could not resolve infrastructure outputs. Is the $(INFRA_STACK) stack deployed?"; \
		exit 1; \
	fi
	@echo "==> Deploying ECS stack $(ECS_STACK)..."
	sam deploy \
		--template-file sam/ecs.yaml \
		--stack-name $(ECS_STACK) \
		--region $(REGION) \
		--capabilities CAPABILITY_IAM \
		--config-file $(SAM_CONFIG) \
		--no-fail-on-empty-changeset \
		--parameter-overrides \
			imageUri=$(REPO_URI):$(IMAGE_TAG) \
			targetGroupArn=$(TG_ARN) \
			privateSubnet1Id=$(PRIV_SUBNET_1) \
			privateSubnet2Id=$(PRIV_SUBNET_2) \
			taskSecurityGroupId=$(TASK_SG) \
			logGroupName=$(LOG_GROUP) \
			redisEndpointAddress=$(REDIS_HOST) \
			redisEndpointPort=$(REDIS_PORT)
	@echo "==> ECS deployment complete."

## Deploy everything: infrastructure first, then ECS
deploy: deploy-infra build deploy-ecs

## Destroy ECS stack
destroy-ecs:
	@echo "==> Destroying ECS stack $(ECS_STACK)..."
	sam delete \
		--stack-name $(ECS_STACK) \
		--region $(REGION) \
		--no-prompts
	@echo "==> ECS stack destroyed."

## Destroy infrastructure stack (deletes ECR images first to avoid non-empty repo error)
destroy-infra:
	@echo "==> Cleaning ECR repository before stack deletion..."
	$(eval REPO_URI := $(call cfn_output,EcrRepositoryUri))
	@if [ -n "$(REPO_URI)" ]; then \
		REPO_NAME=$$(echo "$(REPO_URI)" | cut -d'/' -f2); \
		IMAGE_IDS=$$(aws ecr list-images --repository-name "$$REPO_NAME" --region $(REGION) --query 'imageIds[*]' --output json 2>/dev/null); \
		if [ "$$IMAGE_IDS" != "[]" ] && [ -n "$$IMAGE_IDS" ]; then \
			echo "==> Deleting images from ECR repository $$REPO_NAME..."; \
			aws ecr batch-delete-image --repository-name "$$REPO_NAME" --region $(REGION) --image-ids "$$IMAGE_IDS" > /dev/null; \
		fi; \
	fi
	@echo "==> Destroying infrastructure stack $(INFRA_STACK)..."
	sam delete \
		--stack-name $(INFRA_STACK) \
		--region $(REGION) \
		--no-prompts
	@echo "==> Infrastructure stack destroyed."

## Destroy everything: ECS first, then infrastructure
destroy: destroy-ecs destroy-infra
