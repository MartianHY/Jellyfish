# 使用 Helm 部署 Jellyfish

本文面向 Kubernetes 运维人员，所有命令从 Jellyfish 仓库根目录执行。Chart 位于 `charts/jellyfish`，发布版本为 `0.1.0`，要求 Kubernetes 1.24+、Helm 3。部署包括单副本前端、API、任务 Worker，以及安装/升级前的初始化 Job。Chart 不安装 MySQL 和对象存储，请先准备外部服务。

## 1. 准备依赖和镜像

- 准备与现有 Compose 一致的 MySQL 9.0 数据库（或经过项目验证的兼容版本），先创建空数据库和专用用户，授予建表、迁移与业务读写权限。已有数据库须具有正确的 Alembic 版本；不要手工 stamp 跳过迁移。
- 准备 S3 兼容对象存储，例如 RustFS。应用和浏览器均须能访问媒体 URL；集群内部域名不能作为浏览器使用的媒体地址。可通过 `S3_PUBLIC_BASE_URL` 配置公开媒体域名，并在对象存储端按需配置浏览器 CORS。
- Kubernetes 节点需要能拉取镜像，Pod 需要能访问数据库、对象存储及使用的模型供应商。
- 默认 API 和 Worker 各一份，不提供横向扩容开关；数据库和对象存储负责持久化，应用容器不挂载本地业务数据卷。

用同一源码版本构建两个镜像。下面的仓库地址、标签和域名均为示例，安装前替换为实际值；Chart 中的默认镜像名不代表已有公开镜像。

先在 Harbor 创建 `ai-hub` 项目，授予推送账号写权限。构建机需要 Docker Engine 和 Buildx；先登录一次：

```bash
docker login harbor.netnic.cn
make docker IMAGE_TAG=20261201-1
```

`make docker-ui` 仅构建推送前端，`make docker-api` 仅构建推送后端；Worker 和初始化 Job 共用后端镜像。目标镜像为：

- `harbor.netnic.cn/ai-hub/jellyfish-front:20261201-1`
- `harbor.netnic.cn/ai-hub/jellyfish-backend:20261201-1`

配置好 Harbor 项目和 Docker 登录后，直接 `make docker` 即可构建并推送。默认标签是当前 Git 提交的 12 位短 SHA；包含未提交修改的构建仍使用该标签，发布时建议显式指定唯一的 `IMAGE_TAG`。源码归档没有 Git 信息时必须指定标签。

可通过命令行或项目根目录的 `dockerConfig.mk` 覆盖配置，例如：

```makefile
HARBOR_REGISTRY = harbor.netnic.cn
HARBOR_PROJECT = ai-hub
PLATFORM = linux/amd64
# IMAGE_TAG = 20261201-1
```

命令行变量优先于本地配置。`dockerConfig.mk` 已从 Git 和 Docker 构建上下文排除；登录凭据由 `docker login` 管理，不要写入 Makefile。`HARBOR_REGISTRY` 不含 `https://` 或项目路径。镜像名称可分别通过 `UI_IMAGE`、`API_IMAGE` 覆盖，值为不含标签的完整仓库路径。运行 `make help` 查看入口。

构建使用 [Buildx 的 `--push`](https://docs.docker.com/reference/cli/docker/buildx/build/)，构建成功后直接推送 Harbor，不要求镜像出现在本地 `docker images` 中。默认构建 `linux/amd64`，适配当前服务器；在 ARM 开发机上构建需要 builder 支持目标架构或已配置 QEMU。更换平台可执行 `make docker PLATFORM=linux/arm64 IMAGE_TAG=20261201-1`。Harbor 使用自签证书时，需要在构建机及 builder 中配置信任证书。

前后端是两次独立构建推送，后端失败时前端可能已推送；修复后可仅重跑失败目标。在两者均成功后再更新 Helm 的镜像标签。

镜像平台应匹配节点架构。使用私有镜像仓库时，提前在目标命名空间创建拉取凭据，通过 `imagePullSecrets: [{name: registry-credentials}]` 引用。

### Docker Hub 基础镜像拉取超时

如果构建在 `load metadata for docker.io/library/nginx` 等步骤报访问 `registry-1.docker.io` 超时，表示 builder 拉取基础镜像失败，尚未进入 Harbor 成品镜像推送阶段。将成品镜像地址设置为 Harbor，不会自动改变 Dockerfile 的基础镜像来源。

可以先在能访问 Docker Hub 和 Harbor 的机器上，将项目依赖的三个基础镜像同步到普通的 `ai-hub` 项目。以下命令针对 `linux/amd64` 构建；如果修改了构建平台，也须同步对应平台的镜像：

```bash
docker login harbor.netnic.cn
(
  set -e
  for image in node:20-alpine nginx:1.27-alpine python:3.12-slim; do
    docker pull --platform linux/amd64 "$image"
    docker tag "$image" "harbor.netnic.cn/ai-hub/$image"
    docker push "harbor.netnic.cn/ai-hub/$image"
  done
)
```

确认三个镜像均已成功推送后，在构建服务器的 `dockerConfig.mk` 中添加以下配置（保留原有其他设置）：

```makefile
NODE_IMAGE = harbor.netnic.cn/ai-hub/node:20-alpine
NGINX_IMAGE = harbor.netnic.cn/ai-hub/nginx:1.27-alpine
PYTHON_IMAGE = harbor.netnic.cn/ai-hub/python:3.12-slim
```

然后重新执行 `make docker IMAGE_TAG=20261201-1`。单独运行 Docker 构建时也可传入同名 `--build-arg`。这三个配置仅改变基础镜像来源，默认仍使用上游官方镜像。

如果使用 `docker-container` 驱动，BuildKit 运行于独立容器；只修改 Docker daemon 的镜像加速配置或向 Kubernetes containerd 导入镜像，不能保证这个 builder 使用它们。需要加速原始 `docker.io` 地址时，按 [BuildKit registry mirror 配置](https://docs.docker.com/build/buildkit/configure/#registry-mirror)为 builder 单独配置镜像源。

普通 Harbor 项目不自动代理 Docker Hub。[Harbor Proxy Cache](https://goharbor.io/docs/main/administration/configure-proxy-cache/)是单独的项目配置，首次缓存仍依赖 Harbor 到上游的网络；不能把未配置的普通项目当作代理源。基础镜像可用后，构建仍需访问 Debian 软件源、npm、PyPI 和 Python 依赖源；基础镜像中转不等于完整离线构建。

## 2. 创建 Secret

初始化 Job 使用 `pre-install,pre-upgrade` Hook，在普通 Chart 资源创建之前执行，因此命名空间、Secret、数据库和对象存储必须提前就绪。[Helm Hook 生命周期说明](https://helm.sh/docs/topics/charts_hooks/)。

```bash
kubectl create namespace jellyfish
```

在本地受控目录创建 `jellyfish-secret.yaml`，不要提交到版本库：

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: jellyfish-env
  namespace: jellyfish
type: Opaque
stringData:
  DATABASE_URL: "mysql+aiomysql://jellyfish:REPLACE_WITH_URL_ENCODED_PASSWORD@mysql.example.com:3306/jellyfish"
  S3_ACCESS_KEY_ID: "REPLACE_ME"
  S3_SECRET_ACCESS_KEY: "REPLACE_ME"
  # 仅启用 MCP 时需要；默认关闭。
  MCP_SECRET_KEY: "REPLACE_WITH_RANDOM_SECRET"
  # 仅所选供应商需要时配置。
  OPENAI_API_KEY: ""
```

```bash
chmod 600 jellyfish-secret.yaml
kubectl apply -f jellyfish-secret.yaml
```

数据库 URL 的用户名、密码中的保留字符须按 URL 编码。所有后端进程及初始化 Job 复用此 Secret。Secret 修改后不会自动重启现有进程，须安排重启 API 和 Worker。

## 3. 配置并安装

创建本地 `jellyfish-values.yaml`，下面示例通过同一域名访问前端和 API：

```yaml
backend:
  image:
    repository: harbor.netnic.cn/ai-hub/jellyfish-backend
    tag: "20261201-1"
front:
  image:
    repository: harbor.netnic.cn/ai-hub/jellyfish-front
    tag: "20261201-1"
  backendUrl: ""
existingSecret: jellyfish-env
config:
  CORS_ORIGINS: https://jellyfish.example.com
  S3_ENDPOINT_URL: https://s3.example.com
  S3_REGION_NAME: us-east-1
  S3_BUCKET_NAME: jellyfish
  S3_ADDRESSING_STYLE: path
  S3_PUBLIC_BASE_URL: https://media.example.com/jellyfish
  S3_BASE_PATH: ""
  MCP_ENABLED: "false"
ingress:
  enabled: true
  className: nginx
  host: jellyfish.example.com
  annotations:
    nginx.ingress.kubernetes.io/proxy-body-size: "200m"
    nginx.ingress.kubernetes.io/proxy-read-timeout: "3600"
    nginx.ingress.kubernetes.io/proxy-send-timeout: "3600"
    nginx.ingress.kubernetes.io/proxy-buffering: "off"
  tls:
    - secretName: jellyfish-tls
      hosts: [jellyfish.example.com]
```

提前安装 Ingress Controller、配置 DNS 和 TLS Secret。上述 annotations 仅适用于 ingress-nginx，其他控制器需使用对应参数。Ingress 保留原路径，将 `/api`、`/mcp`、`/health` 转发到 API，`/` 转发到前端；不要添加路径重写。根据上传大小及 SSE 长连接需求调整代理限制。Chart 不创建认证系统，对外发布前在入口设置访问控制。

`front.backendUrl` 是浏览器访问的 API **来源地址**，不附加 `/api/v1`；空字符串表示同源。现有前端 Nginx 镜像本身不代理 API，因此同源模式需要以上 Ingress 路由。分域部署时填入浏览器可访问的完整 API 地址，并相应配置 `CORS_ORIGINS` 和外部路由。

```bash
helm lint charts/jellyfish --strict -f jellyfish-values.yaml
renderDirectory=$(mktemp -d /tmp/codex-jellyfish-helm-XXXXXX)
helm template jf charts/jellyfish -n jellyfish -f jellyfish-values.yaml > "$renderDirectory/rendered.yaml"
# 检查模板后清理：rm -rf "$renderDirectory"
helm upgrade --install jf charts/jellyfish -n jellyfish \
  -f jellyfish-values.yaml --wait --wait-for-jobs --timeout 15m
kubectl get pods,svc,ingress -n jellyfish
curl -fsS https://jellyfish.example.com/health
```

Job 依次执行数据库迁移、系统数据种子、对象存储初始化，任何一步失败即停止发布。成功 Job 自动清理；失败 Job 保留供排查，下一次安装/升级会删除同名旧 Job 并重新执行。默认执行时限 600 秒，可调 `bootstrap.activeDeadlineSeconds`，并使 Helm timeout 留有足够余量。初始化只创建/检查 bucket，不设置公开访问策略或对象存储 CORS；这些由运维配置。

若 bucket 已由运维创建且应用凭据无创建权限，可设置 `bootstrap.initStorage: false`。若已在独立维护流程中完成同版本迁移、种子与存储初始化，可设置 `bootstrap.enabled: false`；禁止以此跳过失败的必要迁移。

Worker 会沿用现有应用行为执行业务文件删除请求。`S3_ORPHAN_CLEANUP_SCOPE` 默认空值，保持孤儿对象清理关闭；不要未经评估指向共享生产存储。

## 4. 不使用 Ingress 的本机验证

在本地 values 设置 `ingress.enabled: false`、`front.backendUrl: http://localhost:8000`、`config.CORS_ORIGINS: http://localhost:7788`，安装后在两个终端分别执行：

```bash
kubectl port-forward -n jellyfish svc/jf-jellyfish-front 7788:80
kubectl port-forward -n jellyfish svc/jf-jellyfish-backend 8000:8000
```

浏览器访问 `http://localhost:7788`，健康检查为 `http://localhost:8000/health`。其他电脑不能直接使用这组 localhost 地址。

## 5. 常用参数

| 参数 | 用途 |
| --- | --- |
| `backend.image` / `front.image` | 镜像 repository、tag、pullPolicy；Worker 和 Job 使用 backend 镜像 |
| `existingSecret` | 已创建的后端 Secret 名称，必填 |
| `config` | 后端非敏感环境变量，以字符串传入；同时用于 API、Worker、Job |
| `backend.resources` / `worker.resources` / `front.resources` | CPU/内存资源，按实际生成任务负载调整 |
| `bootstrap.resources` | 初始化 Job 资源 |
| `imagePullSecrets` | 同命名空间镜像拉取 Secret 列表 |
| `ingress.*` | 可选入口，默认关闭 |
| `nodeSelector` / `tolerations` / `affinity` | 所有应用 Pod 和初始化 Job 的调度配置 |

不要在 `config` 重复设置 Secret 中的键：显式环境变量优先于 `envFrom`。完整默认值见 `charts/jellyfish/values.yaml`。资源名称格式为 `<release>-jellyfish-<component>`，本例使用 `jf` release。

## 6. 升级、回退和排查

升级前备份 MySQL 和 bucket，确认可恢复，暂停业务提交并等待运行任务结束。由于迁移 Hook 在旧版 Pod 停止前执行，涉及 schema 变化时先停 API 和 Worker，避免旧进程同时访问新结构：

```bash
kubectl scale deployment/jf-jellyfish-backend deployment/jf-jellyfish-worker -n jellyfish --replicas=0
# 修改本地 values 中的两个镜像标签后执行；成功时恢复 Chart 固定的一份副本。
helm upgrade jf charts/jellyfish -n jellyfish -f jellyfish-values.yaml \
  --wait --wait-for-jobs --timeout 15m
```

同一数据库不要并发执行多个 release 的迁移。初始化失败时保持维护窗口，检查失败 Job 后再决定重试或恢复旧版本。Helm 回退仅回退 Kubernetes 资源，不能撤销数据库迁移和业务写入；按[数据库升级与回退](database-upgrade.md)确认 schema 兼容性或先恢复备份，再执行 `helm rollback jf <revision> -n jellyfish --wait --timeout 15m`。不要把自动回滚视为数据库恢复手段。

```bash
helm history jf -n jellyfish
kubectl logs -n jellyfish job/jf-jellyfish-bootstrap
kubectl logs -n jellyfish deployment/jf-jellyfish-backend
kubectl logs -n jellyfish deployment/jf-jellyfish-worker
kubectl describe pod -n jellyfish <pod名称>
```

- `ImagePullBackOff`：检查镜像标签、节点架构和拉取凭据。
- 初始化 Job 失败：检查 Secret、数据库网络/权限、Alembic 版本和 bucket 权限。
- 页面能打开但 API 失败：检查 Ingress `/api` 路由、浏览器 `env.js` 中的地址及 CORS。
- 素材无法显示：检查浏览器访问的对象存储地址、权限、CORS 和 HTTPS 混合内容。
- `/health` 只表示 API 进程响应，不替代数据库、存储或模型生成验收；还需在页面实际创建项目、上传素材并运行一次任务。

卸载应用使用 `helm uninstall jf -n jellyfish`。外部数据库、对象存储、手工创建的 Secret 不属于 Chart，仍需独立管理。失败的 Hook Job 也可能保留；确认日志留存后按目标资源处理。不要在卸载时删除业务数据库或媒体。

如需分发离线 Chart 包：`helm package charts/jellyfish --destination "$(mktemp -d /tmp/codex-jellyfish-package-XXXXXX)"`；生成的 `.tgz` 不包含业务镜像，仍需将镜像同步到目标集群可访问的仓库。
