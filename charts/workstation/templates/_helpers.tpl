{{- define "workstation.name" -}}
{{- $user := required "userName is required" .Values.userName -}}
{{- if or (not (regexMatch "^[a-z][a-z0-9-]{0,39}$" $user)) (hasSuffix "-" $user) -}}
{{- fail "Invalid userName" -}}
{{- end -}}
{{- if not (has .Values.ideName (list "codeblocks" "vscode" "spyder" "jupyter" "bluej" "eclipse" "geany")) -}}
{{- fail "Unsupported IDE" -}}
{{- end -}}
{{- if ne .Values.service.type "ClusterIP" -}}{{- fail "Workstations must use ClusterIP" -}}{{- end -}}
{{- if and .Values.storage.userPvc (ne .Values.storage.userPvc (printf "home-%s" $user)) -}}
{{- fail "Personal PVC must be home-<userName>" -}}
{{- end -}}
{{- printf "workstation-%s-%s" $user .Values.ideName -}}
{{- end -}}
{{- define "workstation.labels" -}}
app.kubernetes.io/name: {{ .Values.ideName }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/part-of: actaas
app.kubernetes.io/component: workstation
actaas/user: {{ .Values.userName | quote }}
actaas/ide: {{ .Values.ideName | quote }}
{{- end -}}
