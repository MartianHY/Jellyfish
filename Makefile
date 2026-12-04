# Local overrides are optional and are not committed or sent to Docker.
-include dockerConfig.mk

.DEFAULT_GOAL := help

HARBOR_REGISTRY ?= harbor.netnic.cn
HARBOR_PROJECT ?= ai-hub
IMAGE_TAG ?= $(shell git rev-parse --short=12 HEAD)
PLATFORM ?= linux/amd64
NODE_IMAGE ?= node:20-alpine
NGINX_IMAGE ?= nginx:1.27-alpine
PYTHON_IMAGE ?= python:3.12-slim

UI_IMAGE ?= $(HARBOR_REGISTRY)/$(HARBOR_PROJECT)/jellyfish-front
API_IMAGE ?= $(HARBOR_REGISTRY)/$(HARBOR_PROJECT)/jellyfish-backend
helm ?= helm
chart ?= charts/jellyfish
release ?= jellyfish
namespace ?= jellyfish
deployTimeout ?= 15m
imagePullSecret ?= harbor-secret

.PHONY: help docker docker-ui docker-api dockerConfig deploy deployRelease

help:
	@printf '%s\n' \
	  'make docker      构建并推送前端和 API 镜像（Worker 共用 API 镜像）' \
	  'make docker-ui   仅构建并推送前端镜像' \
	  'make docker-api  仅构建并推送 API 镜像' \
	  'make deploy      git pull --ff-only → 构建推送 → 升级现有 Helm release' \
	  '部署默认：release=$(release) namespace=$(namespace)，可用 IMAGE_TAG 指定版本' \
	  '默认仓库：$(HARBOR_REGISTRY)/$(HARBOR_PROJECT)，平台：$(PLATFORM)' \
	  '首次使用：创建 Harbor 项目，再执行 docker login $(HARBOR_REGISTRY)' \
	  '基础镜像地址可通过 NODE_IMAGE、NGINX_IMAGE、PYTHON_IMAGE 覆盖' \
	  '可在 dockerConfig.mk 或命令行覆盖配置，例如 make docker IMAGE_TAG=v1.0.0'

# 拉取后重新读取 Makefile，确保默认标签取自更新后的 HEAD。
deploy:
	git pull --ff-only
	$(MAKE) deployRelease

deployRelease:
	$(MAKE) docker IMAGE_TAG="$(IMAGE_TAG)"
	$(helm) upgrade "$(release)" "$(chart)" --namespace "$(namespace)" --reuse-values \
	  --set-string 'backend.image.repository=$(API_IMAGE)' --set-string 'backend.image.tag=$(IMAGE_TAG)' \
	  --set-string 'front.image.repository=$(UI_IMAGE)' --set-string 'front.image.tag=$(IMAGE_TAG)' \
	  --set-string 'imagePullSecrets[0].name=$(imagePullSecret)' --wait --timeout "$(deployTimeout)"

docker: docker-ui docker-api

docker-ui: dockerConfig
	docker buildx build --platform "$(PLATFORM)" --file deploy/docker/front.Dockerfile --build-arg "NODE_IMAGE=$(NODE_IMAGE)" --build-arg "NGINX_IMAGE=$(NGINX_IMAGE)" --tag "$(UI_IMAGE):$(IMAGE_TAG)" --push .
	@printf '%s\n' '已推送：$(UI_IMAGE):$(IMAGE_TAG)'

docker-api: dockerConfig
	docker buildx build --platform "$(PLATFORM)" --file deploy/docker/backend.Dockerfile --build-arg "PYTHON_IMAGE=$(PYTHON_IMAGE)" --tag "$(API_IMAGE):$(IMAGE_TAG)" --push .
	@printf '%s\n' '已推送：$(API_IMAGE):$(IMAGE_TAG)'

# Validate the destination before starting a build or contacting the registry.
dockerConfig:
	@test -n "$(HARBOR_REGISTRY)" || { printf '%s\n' 'HARBOR_REGISTRY 不能为空'; exit 1; }
	@case "$(HARBOR_REGISTRY)" in *://*|*/*) printf '%s\n' 'HARBOR_REGISTRY 仅填写主机名和可选端口，不含协议或路径'; exit 1 ;; esac
	@test -n "$(HARBOR_PROJECT)" || { printf '%s\n' 'HARBOR_PROJECT 不能为空'; exit 1; }
	@test -n "$(IMAGE_TAG)" || { printf '%s\n' 'IMAGE_TAG 不能为空；非 Git 源码请显式指定标签'; exit 1; }
	@test -n "$(PLATFORM)" || { printf '%s\n' 'PLATFORM 不能为空'; exit 1; }
