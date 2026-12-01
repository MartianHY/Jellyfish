# Local overrides are optional and are not committed or sent to Docker.
-include dockerConfig.mk

.DEFAULT_GOAL := help

HARBOR_REGISTRY ?= harbor.netnic.cn
HARBOR_PROJECT ?= ai-hub
IMAGE_TAG ?= $(shell git rev-parse --short=12 HEAD)
PLATFORM ?= linux/amd64

UI_IMAGE ?= $(HARBOR_REGISTRY)/$(HARBOR_PROJECT)/jellyfish-front
API_IMAGE ?= $(HARBOR_REGISTRY)/$(HARBOR_PROJECT)/jellyfish-backend

.PHONY: help docker docker-ui docker-api dockerConfig

help:
	@printf '%s\n' \
	  'make docker      构建并推送前端和 API 镜像（Worker 共用 API 镜像）' \
	  'make docker-ui   仅构建并推送前端镜像' \
	  'make docker-api  仅构建并推送 API 镜像' \
	  '默认仓库：$(HARBOR_REGISTRY)/$(HARBOR_PROJECT)，平台：$(PLATFORM)' \
	  '首次使用：创建 Harbor 项目，再执行 docker login $(HARBOR_REGISTRY)' \
	  '可在 dockerConfig.mk 或命令行覆盖配置，例如 make docker IMAGE_TAG=v1.0.0'

docker: docker-ui docker-api

docker-ui: dockerConfig
	docker buildx build --platform "$(PLATFORM)" --file deploy/docker/front.Dockerfile --tag "$(UI_IMAGE):$(IMAGE_TAG)" --push .
	@printf '%s\n' '已推送：$(UI_IMAGE):$(IMAGE_TAG)'

docker-api: dockerConfig
	docker buildx build --platform "$(PLATFORM)" --file deploy/docker/backend.Dockerfile --tag "$(API_IMAGE):$(IMAGE_TAG)" --push .
	@printf '%s\n' '已推送：$(API_IMAGE):$(IMAGE_TAG)'

# Validate the destination before starting a build or contacting the registry.
dockerConfig:
	@test -n "$(HARBOR_REGISTRY)" || { printf '%s\n' 'HARBOR_REGISTRY 不能为空'; exit 1; }
	@case "$(HARBOR_REGISTRY)" in *://*|*/*) printf '%s\n' 'HARBOR_REGISTRY 仅填写主机名和可选端口，不含协议或路径'; exit 1 ;; esac
	@test -n "$(HARBOR_PROJECT)" || { printf '%s\n' 'HARBOR_PROJECT 不能为空'; exit 1; }
	@test -n "$(IMAGE_TAG)" || { printf '%s\n' 'IMAGE_TAG 不能为空；非 Git 源码请显式指定标签'; exit 1; }
	@test -n "$(PLATFORM)" || { printf '%s\n' 'PLATFORM 不能为空'; exit 1; }
