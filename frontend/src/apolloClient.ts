import {
  ApolloClient,
  ApolloLink,
  InMemoryCache,
  HttpLink,
  split,
} from '@apollo/client';
import { GraphQLWsLink } from '@apollo/client/link/subscriptions';
import { getMainDefinition } from '@apollo/client/utilities';
import { createClient } from 'graphql-ws';
import { getStoredSession } from './auth';

const API_OVERRIDE_KEY = 'vd_api_url';

function resolveEndpoints(): { httpUrl: string; wsUrl: string } {
  const params = new URLSearchParams(window.location.search);
  const queryApi = params.get('api');
  if (queryApi) {
    sessionStorage.setItem(API_OVERRIDE_KEY, queryApi);
  }

  const httpUrl =
    queryApi ||
    sessionStorage.getItem(API_OVERRIDE_KEY) ||
    import.meta.env.VITE_GRAPHQL_URL ||
    '/graphql';

  if (import.meta.env.VITE_GRAPHQL_WS_URL && !queryApi) {
    return { httpUrl, wsUrl: import.meta.env.VITE_GRAPHQL_WS_URL };
  }

  if (httpUrl.startsWith('http://') || httpUrl.startsWith('https://')) {
    return {
      httpUrl,
      wsUrl: httpUrl.replace(/^http/, 'ws'),
    };
  }

  const wsProto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return {
    httpUrl,
    wsUrl: `${wsProto}//${window.location.host}${httpUrl}`,
  };
}

const { httpUrl: HTTP_ENDPOINT, wsUrl: WS_ENDPOINT } = resolveEndpoints();

type WsListener = (connected: boolean) => void;
const wsListeners = new Set<WsListener>();
let wsConnected = false;

function setWsConnected(next: boolean) {
  wsConnected = next;
  wsListeners.forEach((fn) => fn(next));
}

export function subscribeWsStatus(listener: WsListener): () => void {
  listener(wsConnected);
  wsListeners.add(listener);
  return () => wsListeners.delete(listener);
}

const authLink = new ApolloLink((operation, forward) => {
  const session = getStoredSession();
  if (session?.token) {
    operation.setContext(({ headers = {} }) => ({
      headers: {
        ...headers,
        Authorization: `Bearer ${session.token}`,
      },
    }));
  }
  return forward(operation);
});

const httpLink = authLink.concat(new HttpLink({ uri: HTTP_ENDPOINT }));

const wsClient = createClient({
  url: WS_ENDPOINT,
  keepAlive: 15_000,
  retryAttempts: Infinity,
  shouldRetry: () => true,
  connectionParams: () => {
    const session = getStoredSession();
    return session?.token ? { Authorization: `Bearer ${session.token}` } : {};
  },
  on: {
    connected: () => setWsConnected(true),
    closed: () => setWsConnected(false),
    error: () => setWsConnected(false),
  },
});

const wsLink = new GraphQLWsLink(wsClient);

const splitLink = split(
  ({ query }) => {
    const definition = getMainDefinition(query);
    return (
      definition.kind === 'OperationDefinition' &&
      definition.operation === 'subscription'
    );
  },
  wsLink,
  httpLink
);

export const apolloClient = new ApolloClient({
  link: splitLink,
  cache: new InMemoryCache({
    typePolicies: {
      Query: {
        fields: {
          messages: { merge: false },
        },
      },
    },
  }),
});

export async function resetApolloSession(): Promise<void> {
  wsClient.terminate();
  await apolloClient.clearStore();
}
