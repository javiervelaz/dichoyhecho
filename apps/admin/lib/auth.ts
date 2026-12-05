import "server-only";
import { headers } from "next/headers";

/** Usuario autenticado por el proxy (basic auth). Va a linked_by: quién verificó. */
export async function currentUser(): Promise<string> {
  const user = (await headers()).get("x-admin-user");
  if (!user) throw new Error("Sin usuario autenticado");
  return user;
}
