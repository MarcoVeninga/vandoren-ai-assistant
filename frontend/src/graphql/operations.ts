import { gql } from '@apollo/client';

export type Role = 'USER' | 'ASSISTANT' | 'SYSTEM';
export type MessageStatus = 'PENDING' | 'STREAMING' | 'COMPLETED' | 'ERROR';

export interface Machine {
  id: string;
  name: string;
  location: string;
  plcEndpoint: string;
}

export interface Message {
  id: string;
  machineId: string;
  role: Role;
  content: string;
  status: MessageStatus;
  createdAt: string;
  replyToId?: string | null;
  userName?: string | null;
  payload?: Melding | null;
}

export interface MeldingStap {
  nr: number;
  wie?: string;
  tekst: string;
  waarom?: string;
}

/** Storingsmelding zoals die als .json binnenkomt via pushMelding / POST /melding. */
export interface Melding {
  melding_id?: string;
  bron?: string;
  gestart?: string;
  open?: boolean;
  code?: string;
  plc_type?: string;
  titel?: string;
  tekst?: string;
  operator_stappen?: MeldingStap[];
  monteur_stappen?: MeldingStap[];
}

const MESSAGE_FIELDS = gql`
  fragment MessageFields on Message {
    id
    machineId
    role
    content
    status
    createdAt
    replyToId
    userName
    payload
  }
`;

export const GET_MACHINES = gql`
  query GetMachines {
    machines {
      id
      name
      location
      plcEndpoint
    }
  }
`;

export const GET_MESSAGES = gql`
  ${MESSAGE_FIELDS}
  query GetMessages($machineId: ID!) {
    messages(machineId: $machineId) {
      ...MessageFields
    }
  }
`;

export const SEND_PROMPT = gql`
  ${MESSAGE_FIELDS}
  mutation SendPrompt($content: String!, $machineId: ID!, $userName: String) {
    sendPrompt(content: $content, machineId: $machineId, userName: $userName) {
      ...MessageFields
    }
  }
`;

export const CLEAR_MESSAGES = gql`
  mutation ClearMessages($machineId: ID!) {
    clearMessages(machineId: $machineId)
  }
`;

export const MESSAGE_UPDATED_SUBSCRIPTION = gql`
  ${MESSAGE_FIELDS}
  subscription OnMessageUpdated($machineId: ID!) {
    messageUpdated(machineId: $machineId) {
      ...MessageFields
    }
  }
`;

export const MESSAGES_CLEARED_SUBSCRIPTION = gql`
  subscription OnMessagesCleared($machineId: ID!) {
    messagesCleared(machineId: $machineId)
  }
`;
