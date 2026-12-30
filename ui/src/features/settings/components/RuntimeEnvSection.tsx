import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Badge } from "@langchain/macaw-components/Badge"
import { Button } from "@langchain/macaw-components/Button"
import { Input } from "@langchain/macaw-components/Input"
import { Skeleton } from "@langchain/macaw-components/Skeleton"

import { SettingsSection } from "@/components/AppShell"
import { api } from "@/lib/api"
import type { RuntimeEnvCategoryId, RuntimeEnvVar } from "@/lib/api"

export function RuntimeEnvSection() {
  const queryClient = useQueryClient()
  const [activeCategory, setActiveCategory] =
    useState<RuntimeEnvCategoryId>("llm")
  const [drafts, setDrafts] = useState<Record<string, string | null>>({})
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">(
    "idle"
  )
  const [feedback, setFeedback] = useState<{
    kind: "success" | "error"
    text: string
  } | null>(null)

  const envQuery = useQuery({
    queryKey: ["admin", "runtime-env"],
    queryFn: () => api.getRuntimeEnv(),
  })

  const saveMutation = useMutation({
    mutationFn: (updates: Record<string, string | null>) =>
      api.updateRuntimeEnv(updates),
    onSuccess: (nextData) => {
      queryClient.setQueryData(["admin", "runtime-env"], nextData)
      void queryClient.invalidateQueries({ queryKey: ["options"] })
      void queryClient.invalidateQueries({ queryKey: ["auth-methods"] })
      setDrafts({})
      setFeedback({
        kind: "success",
        text: "Environment variables saved and applied live.",
      })
    },
    onError: (err) => {
      setFeedback({
        kind: "error",
        text:
          err instanceof Error
            ? err.message
            : "Failed to save environment variables.",
      })
    },
  })

  if (envQuery.isLoading) {
    return (
      <SettingsSection
        title="Environment & credentials"
        description="Configure LLM API keys, GitHub OAuth, Slack, Linear, and sandbox settings directly in the app."
      >
        <div className="p-space-4">
          <Skeleton className="h-32 w-full" />
        </div>
      </SettingsSection>
    )
  }

  if (envQuery.isError || !envQuery.data) {
    return (
      <SettingsSection
        title="Environment & credentials"
        description="Configure LLM API keys, GitHub OAuth, Slack, Linear, and sandbox settings directly in the app."
      >
        <div className="p-space-4 text-xs text-error">
          Failed to load runtime environment variables.
        </div>
      </SettingsSection>
    )
  }

  const data = envQuery.data
  const currentCategory =
    data.categories.find((cat) => cat.id === activeCategory) ??
    data.categories[0]
  const dirtyCount = Object.keys(drafts).length

  const setDraftValue = (variable: RuntimeEnvVar, next: string) => {
    setFeedback(null)
    if (!variable.secret && next === (variable.value ?? "")) {
      setDrafts((prev) => {
        const copy = { ...prev }
        delete copy[variable.key]
        return copy
      })
      return
    }
    if (variable.secret && next === "") {
      setDrafts((prev) => {
        const copy = { ...prev }
        delete copy[variable.key]
        return copy
      })
      return
    }
    setDrafts((prev) => ({ ...prev, [variable.key]: next }))
  }

  const clearVariable = (key: string) => {
    setFeedback(null)
    setDrafts((prev) => ({ ...prev, [key]: null }))
  }

  const undoDraft = (key: string) => {
    setDrafts((prev) => {
      const copy = { ...prev }
      delete copy[key]
      return copy
    })
  }

  const copyCallback = async () => {
    try {
      await navigator.clipboard.writeText(data.github_oauth_callback_url)
      setCopyState("copied")
    } catch {
      setCopyState("failed")
    }
  }

  return (
    <SettingsSection
      title="Environment & credentials"
      description="Values saved here are encrypted with Fernet in PostgreSQL and applied immediately with no container restart."
    >
      <div className="flex flex-wrap gap-1.5 border-b border-border-default px-space-4 py-3">
        {data.categories.map((cat) => {
          const isActive = cat.id === currentCategory.id
          return (
            <button
              key={cat.id}
              type="button"
              onClick={() => setActiveCategory(cat.id)}
              className={
                isActive
                  ? "rounded-md bg-surface-level-2-hover px-2.5 py-1 text-xs font-medium text-primary"
                  : "rounded-md px-2.5 py-1 text-xs text-secondary hover:bg-surface-level-2-hover hover:text-primary"
              }
            >
              {cat.title}
            </button>
          )
        })}
      </div>

      <div className="flex flex-col divide-y divide-border-default">
        <div className="flex flex-col gap-1 px-space-4 py-3">
          <span className="text-xs font-medium text-primary">
            {currentCategory.title}
          </span>
          <span className="text-xs/relaxed text-secondary">
            {currentCategory.description}
          </span>
        </div>

        {currentCategory.id === "github" && (
          <div className="flex flex-col gap-2 bg-surface-level-2/40 px-space-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-xs font-medium text-primary">
                  OAuth Callback URL
                </span>
                <Badge
                  color={data.github_oauth_ready ? "success" : "secondary"}
                  size="xxs"
                >
                  {data.github_oauth_ready
                    ? "GitHub OAuth Active"
                    : "Not Configured"}
                </Badge>
              </div>
              <Button
                size="xs"
                color="secondary"
                variant="outlined"
                onClick={() => void copyCallback()}
              >
                {copyState === "copied"
                  ? "Copied"
                  : copyState === "failed"
                    ? "Copy failed"
                    : "Copy URL"}
              </Button>
            </div>
            <code className="break-all rounded border border-border-default bg-surface-level-1 px-2.5 py-1.5 font-mono text-xs text-primary">
              {data.github_oauth_callback_url}
            </code>
            <span className="text-xs/relaxed text-secondary">
              Register this callback URL in your GitHub OAuth App or GitHub App
              settings, then paste Client ID and Client Secret below.
            </span>
          </div>
        )}

        {currentCategory.variables.map((variable) => {
          const hasDraft = Object.prototype.hasOwnProperty.call(
            drafts,
            variable.key
          )
          const draftValue = drafts[variable.key]
          const isMarkedClear = hasDraft && draftValue === null
          const displayValue = variable.secret
            ? typeof draftValue === "string"
              ? draftValue
              : ""
            : typeof draftValue === "string"
              ? draftValue
              : (variable.value ?? "")

          const statusLabel = isMarkedClear
            ? variable.has_base_env
              ? "Will revert to server env"
              : "Will clear"
            : variable.source === "database"
              ? "Saved in app"
              : variable.source === "env"
                ? "From server env"
                : "Not set"

          const badgeColor = isMarkedClear
            ? "warning"
            : variable.source === "database"
              ? "success"
              : "secondary"

          return (
            <div
              key={variable.key}
              className="flex flex-col gap-2 px-space-4 py-3.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <label
                    htmlFor={`env-${variable.key}`}
                    className="text-sm font-medium text-primary"
                  >
                    {variable.label}
                  </label>
                  <code className="rounded bg-surface-level-2 px-1.5 py-0.5 font-mono text-[11px] text-secondary">
                    {variable.key}
                  </code>
                  <Badge color={badgeColor} size="xxs">
                    {statusLabel}
                  </Badge>
                </div>
                <div className="flex items-center gap-1.5">
                  {hasDraft && (
                    <Button
                      size="xs"
                      color="secondary"
                      variant="outlined"
                      onClick={() => undoDraft(variable.key)}
                    >
                      Undo
                    </Button>
                  )}
                  {variable.source === "database" && !isMarkedClear && (
                    <Button
                      size="xs"
                      color="error"
                      variant="outlined"
                      onClick={() => clearVariable(variable.key)}
                    >
                      Clear
                    </Button>
                  )}
                </div>
              </div>

              <span className="text-xs/relaxed text-secondary">
                {variable.description}
              </span>

              {variable.multiline ? (
                <textarea
                  id={`env-${variable.key}`}
                  rows={4}
                  disabled={isMarkedClear}
                  value={displayValue}
                  placeholder={
                    variable.secret && variable.masked_preview
                      ? `Stored (${variable.masked_preview}) — paste new value to replace`
                      : variable.placeholder
                  }
                  onChange={(e) => setDraftValue(variable, e.target.value)}
                  className="w-full rounded-md border border-border-default bg-surface-level-1 px-3 py-2 font-mono text-xs text-primary placeholder:text-tertiary focus:outline-none focus:ring-1 focus:ring-border-strong disabled:opacity-50"
                />
              ) : (
                <Input
                  id={`env-${variable.key}`}
                  type={variable.secret ? "password" : "text"}
                  disabled={isMarkedClear}
                  value={displayValue}
                  placeholder={
                    variable.secret && variable.masked_preview
                      ? `Stored (${variable.masked_preview}) — enter new value to replace`
                      : variable.placeholder
                  }
                  onChange={(value) => setDraftValue(variable, value)}
                  className="font-mono text-xs"
                />
              )}
            </div>
          )
        })}

        <div className="flex flex-wrap items-center justify-between gap-3 px-space-4 py-3.5">
          <div className="text-xs">
            {feedback ? (
              <span
                className={
                  feedback.kind === "success" ? "text-success" : "text-error"
                }
              >
                {feedback.text}
              </span>
            ) : (
              <span className="text-secondary">
                {dirtyCount > 0
                  ? `${dirtyCount} unsaved change${dirtyCount === 1 ? "" : "s"}`
                  : "All changes saved"}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {dirtyCount > 0 && (
              <Button
                size="xs"
                color="secondary"
                variant="outlined"
                onClick={() => setDrafts({})}
                disabled={saveMutation.isPending}
              >
                Reset
              </Button>
            )}
            <Button
              size="xs"
              disabled={dirtyCount === 0 || saveMutation.isPending}
              onClick={() => saveMutation.mutate(drafts)}
            >
              {saveMutation.isPending ? "Saving..." : "Save changes"}
            </Button>
          </div>
        </div>
      </div>
    </SettingsSection>
  )
}
