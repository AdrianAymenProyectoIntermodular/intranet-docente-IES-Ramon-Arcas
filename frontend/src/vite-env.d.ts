/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL: string
  readonly VITE_GOOGLE_CLIENT_ID: string
  readonly VITE_VAPID_PUBLIC_KEY?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

interface CredentialResponse {
  credential?: string
}

interface GoogleAccountsId {
  initialize: (config: {
    client_id: string
    callback: (response: CredentialResponse) => void
    /** Usa FedCM en el botón (Chrome) para evitar popup bloqueado. */
    use_fedcm_for_button?: boolean
  }) => void
  renderButton: (
    parent: HTMLElement,
    options: { theme?: string; size?: string; text?: string; width?: number },
  ) => void
}

interface CodeResponse {
  code?: string
  state?: string
  scope?: string
  error?: string
  error_description?: string
}

interface CodeClient {
  requestCode: () => void
}

interface GoogleAccountsOauth2 {
  initCodeClient: (config: {
    client_id: string
    scope: string
    ux_mode?: 'popup' | 'redirect'
    state?: string
    include_granted_scopes?: boolean
    select_account?: boolean
    prompt?: string
    callback: (response: CodeResponse) => void
    error_callback?: (error: { type: string }) => void
  }) => CodeClient
}

interface Window {
  google?: {
    accounts: {
      id: GoogleAccountsId
      oauth2: GoogleAccountsOauth2
    }
  }
}
