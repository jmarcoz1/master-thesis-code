{{- define "vscode.name" -}}
{{- $user := required "userName is required" .Values.userName -}}
{{- if not (regexMatch "^[a-z][a-z0-9-]{0,39}$" $user) -}}
{{- fail "userName must start with a lowercase letter and contain at most 40 lowercase letters, digits or hyphens" -}}
{{- end -}}
{{- if hasSuffix "-" $user -}}{{- fail "userName must not end with a hyphen" -}}{{- end -}}
{{- printf "workstation-%s-vscode" $user -}}
{{- end -}}
{{- define "vscode.labels" -}}
app.kubernetes.io/name: vscode
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/part-of: actaas
actaas/user: {{ .Values.userName | quote }}
{{- end -}}
