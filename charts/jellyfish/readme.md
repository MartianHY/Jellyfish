# Jellyfish Helm Chart

[部署命令](../../docs/development/guides/helm-deployment.md)。复制 `valuesExample.yaml` 填写外部 MinIO 和镜像版本，一条 Helm 命令启动 MySQL、API、Worker 和前端；默认通过节点端口 30788 访问，无需 Ingress。数据库密码自动生成，MySQL 数据卷和密码 Secret 保留。
