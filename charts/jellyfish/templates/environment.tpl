{{- define "app.environment" -}}
envFrom:
  - secretRef:
      name: {{ include "app.secretName" . }}
env:
  - name: S3_ENDPOINT_URL
    value: {{ .Values.storage.endpoint | quote }}
  - name: S3_REGION_NAME
    value: {{ .Values.storage.region | quote }}
  - name: S3_BUCKET_NAME
    value: {{ .Values.storage.bucket | quote }}
  - name: S3_ADDRESSING_STYLE
    value: path
  - name: S3_BASE_PATH
    value: {{ .Values.storage.basePath | quote }}
  - name: S3_PUBLIC_BASE_URL
    value: {{ .Values.storage.publicBaseUrl | quote }}
  {{- range $key, $value := .Values.config }}
  - name: {{ $key }}
    value: {{ $value | toString | quote }}
  {{- end }}
{{- end -}}
