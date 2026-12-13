import { api } from "../api/client";
import { errorDetail } from "./barrier";
import type { DeskScopeItem } from "../types";

/** Where a question typed on the Argus Overview waits for `DeskStart`, which puts it into its ask box. */
export const DESK_QUESTION_KEY = "arp.desk.question";

export interface RefusedFile { filename: string; detail: string }

const refusedKey = (chatId: number | string) => `arp.desk.refused.${chatId}`;

export function readRefused(chatId: number | string): RefusedFile[] {
  try {
    return JSON.parse(sessionStorage.getItem(refusedKey(chatId)) ?? "[]");
  } catch {
    return [];
  }
}

/** Uploads the files into the chat one after the other; a refused file does not stop the others, its reason is kept. */
export async function uploadFiles(chatId: number, files: File[]): Promise<void> {
  const refused = readRefused(chatId);
  for (const file of files) {
    try {
      await api.uploadDeskFile(chatId, file);
    } catch (err) {
      refused.push({ filename: file.name, detail: errorDetail(err as Error) });
    }
  }
  sessionStorage.setItem(refusedKey(chatId), JSON.stringify(refused));
}

/** Starts a chat holding the given scope and the dropped files, then opens it. */
export async function startChatWithFiles(files: File[], scope: Pick<DeskScopeItem, "kind" | "ref">[] = []): Promise<void> {
  const { id } = await api.createDeskChat();
  if (scope.length) await api.putDeskScope(id, scope);
  await uploadFiles(id, files);
  window.location.hash = `#/argus/desk/${id}`;
}
