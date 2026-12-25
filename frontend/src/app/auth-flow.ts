export interface PendingInvitationActions {
  search: string;
  accept: (token: string) => Promise<unknown>;
  onAccepted: () => void;
}

export async function acceptPendingInvitation(actions: PendingInvitationActions): Promise<boolean> {
  const token = new URLSearchParams(actions.search).get("invite");
  if (!token) return false;
  await actions.accept(token);
  actions.onAccepted();
  return true;
}

export function withoutQueryParameter(href: string, parameter: string): string {
  const url = new URL(href);
  url.searchParams.delete(parameter);
  return url.pathname + url.search + url.hash;
}
