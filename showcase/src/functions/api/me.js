import { getUser, json } from "../_lib/auth.js";
export async function onRequestGet({ request, env }) {
  const u = await getUser(request, env);
  return json(u ? { signed_in: true, name: u.name, org: u.org, is_admin: u.groups.has("admin") } : { signed_in: false });
}
