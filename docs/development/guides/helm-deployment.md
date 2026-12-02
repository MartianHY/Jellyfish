# Jellyfish：Helm 部署命令

从 Jellyfish 项目根目录执行。默认同时部署 **MySQL、API、Worker、前端**，不用 Ingress；前端统一代理 API。模型供应商的地址、API Key 和模型在部署后进入 **模型管理 → 供应商 / 模型** 配置。

## 1. 首次准备

```bash
docker login harbor.netnic.cn
kubectl create namespace jellyfish --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret generic harbor-secret -n jellyfish \
  --type=kubernetes.io/dockerconfigjson \
  --from-file=.dockerconfigjson="$HOME/.docker/config.json" \
  --dry-run=client -o yaml | kubectl apply -f -
cp charts/jellyfish/valuesExample.yaml valuesLocal.yaml
vi valuesLocal.yaml
```

只改这几项：

- `backend.image.tag`、`front.image.tag`：填写已经推到 Harbor 的镜像标签；若尚未构建，执行 `make docker IMAGE_TAG=你的标签`。
- `mysql.persistence.storageClass`：示例使用 `openebs-lvm`，按集群实际情况修改；空字符串使用集群默认类。
- `storage.endpoint`、`bucket`、`accessKey`、`secretKey`：填写外部 MinIO 的 S3 API 地址和凭据，端口通常为 **9000**，不是控制台端口。先在 MinIO 创建 bucket。

MinIO 的媒体地址必须能被浏览器和 Pod 访问；使用单独的媒体域名时填写 `storage.publicBaseUrl`。`valuesLocal.yaml` 已加入忽略规则，不要提交真实凭据。

MySQL 默认使用现有的 `mysql:8.0.29`，密码自动生成并保存为 Secret，升级会复用。Chart 不创建 MinIO，也不修改已有 bucket 的策略；模型 API Key 不必写进 Helm。

## 2. 安装 / 更新

```bash
helm upgrade --install jf charts/jellyfish -n jellyfish \
  -f valuesLocal.yaml --wait --timeout 15m
kubectl get pods,svc,pvc -n jellyfish
```

浏览器打开 **`http://服务器IP:30788`**，进入“模型管理”配置供应商和模型。API 与页面使用同一端口，不需要另外开放 8000。节点端口可以在 `service.nodePort` 修改；先仅在可信内网放行此端口。

API 和 Worker 在同一个 Pod，启动前自动等待 MySQL、迁移数据库并初始化系统数据。MySQL 数据保存在 PVC。默认保留官方 MySQL 镜像名；如果调度节点不能访问 Docker Hub，可先中转镜像到 Harbor，再覆盖 `mysql.image.repository` 和 `tag`。

## 3. 看日志

```bash
kubectl logs -n jellyfish deployment/jf-jellyfish-backend -c bootstrap
kubectl logs -n jellyfish deployment/jf-jellyfish-backend -c backend
kubectl logs -n jellyfish deployment/jf-jellyfish-backend -c worker
kubectl logs -n jellyfish deployment/jf-jellyfish-mysql
```

镜像更新使用新标签，在 `valuesLocal.yaml` 修改后重新执行第 2 步。已有业务数据时先备份 MySQL 和 MinIO；不要通过删除 PVC 或 Secret 排查问题。Chart 卸载会保留 MySQL PVC 和数据库密码 Secret；已有数据卷重新安装时，保持相同 release/命名空间，并可通过 `mysql.persistence.existingClaim` 指向原卷。

从旧版 0.1 Chart 升级且已有运行实例时，先等待任务结束，再停止旧 API 和 Worker，随后执行第 2 步；原先使用外部数据库的部署还需迁移数据，不能直接当作新的内置 MySQL：

```bash
kubectl scale deployment -n jellyfish \
  -l 'app.kubernetes.io/instance=jf,app.kubernetes.io/component in (backend,worker)' --replicas=0
```

以后使用 Caddy 时，将域名反向代理到 `服务器IP:30788` 即可，仍不需要 Ingress。所有完整参数保留在 [values.yaml](../../../charts/jellyfish/values.yaml)。
