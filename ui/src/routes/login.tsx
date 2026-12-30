import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect, useMemo, useState } from "react"
import type { FormEvent } from "react"

import { Button } from "@langchain/macaw-components/Button"
import { Card } from "@langchain/macaw-components/Card"
import { Input } from "@langchain/macaw-components/Input"
import { Logo } from "@langchain/macaw-components/Logo"
import { Skeleton } from "@langchain/macaw-components/Skeleton"
import { Text } from "@langchain/macaw-components/Text"
import { GithubLogoIcon } from "@phosphor-icons/react/dist/ssr/GithubLogo"

import { api, loginUrl } from "@/lib/api"
import { pageTitle } from "@/lib/pageTitle"
import {
  DEFAULT_AUTH_REDIRECT,
  consumeAuthRedirect,
  getRememberedAuthRedirect,
  rememberAuthRedirect,
} from "@/lib/auth-redirect"
import { useSession } from "@/lib/session"

type LoginSearch = { redirect?: string }

export const Route = createFileRoute("/login")({
  validateSearch: (search: Record<string, unknown>): LoginSearch => ({
    redirect: typeof search.redirect === "string" ? search.redirect : undefined,
  }),
  head: () => ({ meta: [{ title: pageTitle("Sign in") }] }),
  component: Login,
})

function Login() {
  const session = useSession()
  const authMethodsQuery = useQuery({
    queryKey: ["auth-methods"],
    queryFn: () => api.authMethods(),
    staleTime: 60_000,
    retry: 1,
  })
  const search = Route.useSearch()
  const redirectParam = search.redirect
  const intendedPath = useMemo(
    () =>
      redirectParam
        ? rememberAuthRedirect(redirectParam)
        : (getRememberedAuthRedirect() ?? DEFAULT_AUTH_REDIRECT),
    [redirectParam]
  )
  const authenticatedRedirect = useMemo(
    () => (session.data ? consumeAuthRedirect(redirectParam) : null),
    [redirectParam, session.data]
  )

  const [showTokenForm, setShowTokenForm] = useState(false)
  const [token, setToken] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  if (session.isLoading) {
    return (
      <main className="flex min-h-svh items-center justify-center bg-surface-level-1 p-space-5">
        <Skeleton className="h-40 w-80" />
      </main>
    )
  }

  if (authenticatedRedirect) {
    return <ClientRedirect path={authenticatedRedirect} />
  }

  const methods = authMethodsQuery.data
  const githubEnabled = methods ? methods.github_oauth : true
  const tokenEnabled = methods?.token_login ?? false
  const tokenPrimary = !githubEnabled && tokenEnabled

  const handleTokenSubmit = async (event: FormEvent) => {
    event.preventDefault()
    const trimmed = token.trim()
    if (!trimmed) {
      setError("Enter your access token.")
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const result = await api.tokenLogin(trimmed, intendedPath)
      const target = result.redirect_to || intendedPath || "/"
      window.location.replace(target)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Invalid access token. Try again."
      )
      setSubmitting(false)
    }
  }

  return (
    <main className="flex min-h-svh items-center justify-center bg-surface-level-1 p-space-5">
      <Card
        intent="plain"
        className="flex w-full max-w-md flex-col gap-space-5 p-space-6 shadow-md"
      >
        <div className="flex flex-col items-center gap-space-3 text-center">
          <Logo brand="langchain" variant="logomark" size="lg" />
          <div className="flex flex-col gap-space-1">
            <Text as="h1" variant="h3">
              Sign in to Open SWE
            </Text>
            <Text variant="sm" color="secondary">
              {tokenPrimary
                ? "Enter your access token to sign in. Once inside, configure GitHub OAuth under Admin → Integrations."
                : "Use your GitHub account. We'll configure your default model, reasoning effort, and default repo for Slack/Linear/GitHub triggered runs."}
            </Text>
          </div>
        </div>

        {githubEnabled && (
          <Button
            as={<a href={loginUrl(intendedPath)} />}
            size="md"
            leftDecorator={GithubLogoIcon}
            className="w-full"
          >
            Continue with GitHub
          </Button>
        )}

        {(tokenPrimary || (githubEnabled && tokenEnabled)) && (
          <div className="flex flex-col gap-space-3">
            {githubEnabled && tokenEnabled && !showTokenForm && (
              <button
                type="button"
                onClick={() => setShowTokenForm(true)}
                className="text-xs text-secondary underline-offset-4 hover:text-primary hover:underline"
              >
                Sign in with access token
              </button>
            )}

            {(tokenPrimary || showTokenForm) && (
              <form
                onSubmit={(e) => void handleTokenSubmit(e)}
                className="flex flex-col gap-space-3"
              >
                <div className="flex flex-col gap-1.5">
                  <label
                    htmlFor="login-access-token"
                    className="text-xs font-medium text-primary"
                  >
                    Access token
                  </label>
                  <Input
                    id="login-access-token"
                    type="password"
                    autoComplete="current-password"
                    placeholder="OPEN_SWE_LOCAL_AUTH_TOKEN"
                    value={token}
                    onChange={(value) => setToken(value)}
                    autoFocus={tokenPrimary}
                  />
                </div>
                {error && (
                  <Text variant="xs" color="error">
                    {error}
                  </Text>
                )}
                <Button type="submit" size="md" className="w-full" disabled={submitting}>
                  {submitting ? "Signing in..." : "Sign in with token"}
                </Button>
              </form>
            )}
          </div>
        )}
      </Card>
    </main>
  )
}

function ClientRedirect({ path }: { path: string }) {
  useEffect(() => {
    if (typeof window !== "undefined") window.location.replace(path)
  }, [path])

  return (
    <main className="flex min-h-svh items-center justify-center bg-surface-level-1 p-space-5">
      <Skeleton className="h-40 w-80" />
    </main>
  )
}
