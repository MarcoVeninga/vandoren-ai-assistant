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
