// Private case cards the signed-in user may see (public cards are already in the static landing page).
import { getUser, canView, json } from "../_lib/auth.js";
import { CATALOG } from "../_lib/catalog.js";
export async function onRequestGet({ request, env }) {
  const u = await getUser(request, env);
  if (!u) return json({ cards: [] });
  const cards = [];
  for (const c of CATALOG.cases) if (!c.public && await canView(u, c, env)) cards.push(c.card);
  return json({ cards });
}
