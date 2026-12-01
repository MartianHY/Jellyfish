{{- define "app.environment" -}}
envFrom:
  - secretRef:
      name: {{ required "existingSecret is required" .Values.existingSecret }}
env:
  {{- range $key, $value := .Values.config }}
  - name: {{ $key }}
    value: {{ $value | toString | quote }}
  {{- end }}
{{- end -}}
