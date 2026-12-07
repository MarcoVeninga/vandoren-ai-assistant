import React, { useState, useEffect, useRef } from 'react';
import {
  useQuery,
  useMutation,
  useSubscription,
  type ApolloClient,
} from '@apollo/client';
import { resetApolloSession, subscribeWsStatus } from './apolloClient';
import {
  type AuthSession,
  getStoredSession,
  isKeycloakConfigured,
  loginDev,
  logoutSession,
  startKeycloakLogin,
  completeKeycloakCallback,
} from './auth';
import {
  GET_MACHINES,
  GET_MESSAGES,
  SEND_PROMPT,
  CLEAR_MESSAGES,
  MESSAGE_UPDATED_SUBSCRIPTION,
  MESSAGES_CLEARED_SUBSCRIPTION,
  type Machine,
  type Message,
} from './graphql/operations';

function formatTime(iso: string): string {
  return iso
    ? new Date(iso).toLocaleTimeString('nl-NL', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      })
    : '';
}

function upsertMessage(client: ApolloClient<object>, msg: Message) {
  const vars = { machineId: msg.machineId };
  const existing = client.readQuery<{ messages: Message[] }>({
    query: GET_MESSAGES,
    variables: vars,
  });
  if (!existing) return;

  const current = existing.messages;
  const next = current.some((m) => m.id === msg.id)
    ? current.map((m) => (m.id === msg.id ? msg : m))
    : [...current, msg];

  client.writeQuery({
    query: GET_MESSAGES,
    variables: vars,
    data: { messages: next },
  });
}

function clearMachineCache(client: ApolloClient<object>, machineId: string) {
  client.writeQuery({
    query: GET_MESSAGES,
    variables: { machineId },
    data: { messages: [] },
  });
}

function LoginScreen({
  machines,
  initialError,
  onLoggedIn,
}: {
  machines: Machine[];
  initialError: string;
  onLoggedIn: (s: AuthSession) => void;
}) {
  const [machineId, setMachineId] = useState<string>(machines[0]?.id || '');
  const [devName, setDevName] = useState('');
  const [authError, setAuthError] = useState(initialError);

  useEffect(() => {
    if (!machineId && machines[0]?.id) setMachineId(machines[0].id);
  }, [machines, machineId]);

  useEffect(() => {
    if (initialError) setAuthError(initialError);
  }, [initialError]);

  const handleDevSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!devName.trim() || !machineId) return;
    onLoggedIn(loginDev(devName, machineId));
  };

  const handleKeycloak = async () => {
    if (!machineId) return;
    try {
      await startKeycloakLogin(machineId);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Keycloak fout');
    }
  };

  return (
    <div className="vd-login-page">
      <div className="vd-login-card">
        <div className="vd-login-brand">
          <img
            src={`${import.meta.env.BASE_URL}VANDOREN logo EY-DIAP RGB.png`}
            alt="Vandoren"
            className="vd-logo"
          />
        </div>

        <div className="vd-login-body">
          {authError && <div className="vd-login-error">{authError}</div>}

          <form onSubmit={handleDevSubmit} className="vd-login-form">
            <label className="vd-login-label" htmlFor="vd-machine">
              Machine
            </label>
            <select
              id="vd-machine"
              className="vd-login-select"
              value={machineId}
              onChange={(e) => setMachineId(e.target.value)}
              disabled={machines.length === 0}
            >
              {machines.length === 0 ? (
                <option value="">Machines laden...</option>
              ) : (
                machines.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} ({m.location})
                  </option>
                ))
              )}
            </select>

            {isKeycloakConfigured ? (
              <button
                type="button"
                className="vd-kc-btn"
                onClick={handleKeycloak}
                disabled={!machineId}
              >
                Inloggen met Keycloak
              </button>
            ) : (
              <>
                <label className="vd-login-label" htmlFor="vd-username">
                  Keycloak SSO (lokale dev-login)
                </label>
                <input
                  id="vd-username"
                  type="text"
                  className="vd-login-input"
                  value={devName}
                  onChange={(e) => setDevName(e.target.value)}
                  placeholder="Naam gebruiker..."
                  autoFocus
                />
                <button
                  type="submit"
                  className="vd-kc-btn"
                  disabled={!devName.trim() || !machineId}
                >
                  Inloggen op machine
                </button>
              </>
            )}
          </form>
        </div>
      </div>
    </div>
  );
}

function Workspace({
  session,
  machine,
  onLogout,
}: {
  session: AuthSession;
  machine: Machine;
  onLogout: () => void;
}) {
  const [promptInput, setPromptInput] = useState('');
  const [wsOnline, setWsOnline] = useState(false);

  const hadConnectionRef = useRef(false);
  const endRef = useRef<HTMLDivElement>(null);

  const { data, client, refetch } = useQuery<{ messages: Message[] }>(
    GET_MESSAGES,
    { variables: { machineId: machine.id } }
  );

  useEffect(() => {
    return subscribeWsStatus((connected) => {
      setWsOnline(connected);
      if (connected && hadConnectionRef.current) {
        refetch({ machineId: machine.id }).catch(() => {});
      }
      if (connected) hadConnectionRef.current = true;
    });
  }, [refetch, machine.id]);

  useSubscription<{ messageUpdated: Message }>(MESSAGE_UPDATED_SUBSCRIPTION, {
    variables: { machineId: machine.id },
    onData: ({ data: subData }) => {
      const msg = subData?.data?.messageUpdated;
      if (msg) upsertMessage(client, msg);
    },
  });

  useSubscription<{ messagesCleared: string }>(MESSAGES_CLEARED_SUBSCRIPTION, {
    variables: { machineId: machine.id },
    onData: () => clearMachineCache(client, machine.id),
  });

  const [sendPrompt, { loading: sending, error: sendError }] = useMutation<{
    sendPrompt: Message;
  }>(SEND_PROMPT, {
    onCompleted: (res) => {
      if (res?.sendPrompt) upsertMessage(client, res.sendPrompt);
    },
  });

  const [clearMessages] = useMutation(CLEAR_MESSAGES, {
    onCompleted: () => clearMachineCache(client, machine.id),
  });

  const messages = data?.messages || [];

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'auto' });
  }, [messages]);

  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const content = promptInput.trim();
    if (!content || sending) return;
    setPromptInput('');
    try {
      await sendPrompt({
        variables: {
          content,
          machineId: machine.id,
          userName: session.displayName,
        },
      });
    } catch {
      // Getoond via sendError
    }
  };

  return (
    <div className="vd-shell">
      <header className="vd-header">
        <div className="vd-header-inner">
          <div className="vd-header-left">
            <img
              src={`${import.meta.env.BASE_URL}VANDOREN logo EY-DIAP RGB.png`}
              alt="Vandoren"
              className="vd-logo"
            />
            <div className="vd-machine-badge">
              <span className="vd-machine-name">{machine.name}</span>
              <span className="vd-machine-loc">{machine.location}</span>
            </div>
          </div>

          <div className="vd-actions">
            {messages.length > 0 && (
              <button
                type="button"
                className="vd-clear-btn"
                onClick={() =>
                  clearMessages({ variables: { machineId: machine.id } })
                }
              >
                Wis
              </button>
            )}

            <div className="vd-user-pill">
              <span className="vd-user-name">{session.displayName}</span>
              <button
                type="button"
                className="vd-logout-btn"
                onClick={onLogout}
              >
                Uitloggen
              </button>
            </div>

            <span
              className="vd-status-dot"
              data-online={wsOnline}
              title={wsOnline ? 'Verbonden' : 'Geen verbinding'}
            />
          </div>
        </div>
      </header>

      <main className={`vd-main ${messages.length === 0 ? 'vd-main-empty' : ''}`}>
        {messages.length === 0 ? (
          <div className="vd-standby">
            <span className="vd-pulse" />
            <span>Wachten op melding...</span>
          </div>
        ) : (
          <div className="vd-thread">
            {messages.map((msg) => {
              const isUser = msg.role === 'USER';
              const isStreaming = msg.status === 'STREAMING';
              const showDots =
                (msg.status === 'PENDING' || isStreaming) && !msg.content;

              return (
                <div
                  key={msg.id}
                  className={`vd-item ${isUser ? 'vd-item-user' : 'vd-item-ai'}`}
                >
                  {!isUser && (
                    <img
                      src={`${import.meta.env.BASE_URL}VANDOREN beeldmerk Energetic Yellow.png`}
                      alt=""
                      className="vd-mark"
                    />
                  )}
                  <div className="vd-card">
                    <time className="vd-time">
                      {isUser && msg.userName ? `${msg.userName} • ` : ''}
                      {formatTime(msg.createdAt)}
                    </time>
                    {showDots ? (
                      <div className="vd-dots">
                        <span />
                        <span />
                        <span />
                      </div>
                    ) : (
                      <div
                        className={`vd-content ${isStreaming ? 'vd-streaming' : ''}`}
                      >
                        {msg.content}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
            <div ref={endRef} />
          </div>
        )}
      </main>

      <footer className="vd-footer">
        {sendError && <div className="vd-error">{sendError.message}</div>}
        <form onSubmit={submit} className="vd-composer">
          <input
            type="text"
            className="vd-input"
            value={promptInput}
            onChange={(e) => setPromptInput(e.target.value)}
            placeholder="Prompt..."
            disabled={sending}
          />
          <button
            type="submit"
            className="vd-submit"
            disabled={sending || !promptInput.trim()}
            aria-label="Verstuur"
          >
            ↑
          </button>
        </form>
      </footer>
    </div>
  );
}

export default function App() {
  const [session, setSession] = useState<AuthSession | null>(() =>
    getStoredSession()
  );
  const [callbackError, setCallbackError] = useState('');

  const { data: machinesData } = useQuery<{ machines: Machine[] }>(GET_MACHINES);
  const machines = machinesData?.machines || [];

  useEffect(() => {
    completeKeycloakCallback(machines[0]?.id || 'lijn-1-casepacker')
      .then((kcSession) => {
        if (kcSession) setSession(kcSession);
      })
      .catch((err) =>
        setCallbackError(err instanceof Error ? err.message : 'Keycloak fout')
      );
  }, [machines]);

  const activeMachine = session
    ? machines.find((m) => m.id === session.machineId) ?? machines[0]
    : undefined;

  if (!session || !activeMachine) {
    return (
      <LoginScreen
        machines={machines}
        initialError={callbackError}
        onLoggedIn={setSession}
      />
    );
  }

  return (
    <Workspace
      session={session}
      machine={activeMachine}
      onLogout={async () => {
        await resetApolloSession();
        logoutSession();
        setSession(null);
      }}
    />
  );
}
