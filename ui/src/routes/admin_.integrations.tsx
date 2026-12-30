import { createFileRoute } from "@tanstack/react-router"

import { SettingsPage } from "@/components/AppShell"
import { SlackIntegrationSection } from "@/features/settings/components/AdminSections"
import { MCPConnectionsSection } from "@/features/settings/components/MCPConnectionsSection"
import { RuntimeEnvSection } from "@/features/settings/components/RuntimeEnvSection"
import { pageTitle } from "@/lib/pageTitle"

export const Route = createFileRoute("/admin_/integrations")({
  head: () => ({ meta: [{ title: pageTitle("Integrations") }] }),
  component: () => (
    <SettingsPage
      adminOnly
      title="Integrations"
      description="Configure API keys, GitHub OAuth, Slack, Linear, sandboxes, and MCP servers."
    >
      {(user) => (
        <>
          <RuntimeEnvSection />
          <SlackIntegrationSection
            backendUrl={user.slack_base_url ?? user.api_base_url}
          />
          <MCPConnectionsSection scope="instance" />
        </>
      )}
    </SettingsPage>
  ),
})
