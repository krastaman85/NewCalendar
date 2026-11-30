// Bilanciere – importazione dei moduli controfirmati nell'archivio privato.
// Accetta solo richieste con una chiave monouso il cui hash SHA-256 è in
// public.import_keys e non è scaduto. Senza chiavi valide la funzione rifiuta tutto.
// Carica il file nel bucket privato "moduli" e registra la riga in public.visit_forms.
import { createClient } from "npm:@supabase/supabase-js@2";

const ALLOWED = new Set(["https://email.bluewin.ch", "https://krastaman85.github.io"]);
const CHILDREN = new Set(["Kyan Diasio", "Meryl Diasio", "Entrambi"]);
const MIMES = new Set(["application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic"]);

function cors(origin: string | null) {
  const h: Record<string, string> = {
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "content-type, x-import-key",
    "Vary": "Origin",
  };
  if (origin && ALLOWED.has(origin)) h["Access-Control-Allow-Origin"] = origin;
  return h;
}
async function sha256(s: string) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return Array.from(new Uint8Array(d)).map((b) => b.toString(16).padStart(2, "0")).join("");
}
function reply(status: number, body: unknown, origin: string | null) {
  return new Response(JSON.stringify(body), { status, headers: { ...cors(origin), "Content-Type": "application/json" } });
}

Deno.serve(async (req) => {
  const origin = req.headers.get("origin");
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors(origin) });
  if (req.method !== "POST") return reply(405, { error: "metodo" }, origin);

  const key = req.headers.get("x-import-key") || "";
  if (key.length < 32) return reply(401, { error: "chiave" }, origin);
  const sb = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
  const { data: k } = await sb.from("import_keys").select("key_hash").eq("key_hash", await sha256(key)).gt("expires_at", new Date().toISOString()).maybeSingle();
  if (!k) return reply(401, { error: "chiave" }, origin);

  // Esportazione (solo con chiave valida): {"action":"download","path":"<user_id>/<AAAA-MM>/<file>"}
  if ((req.headers.get("content-type") || "").startsWith("application/json")) {
    const body = await req.json().catch(() => ({}));
    if (body.action !== "download" || typeof body.path !== "string") return reply(400, { error: "azione" }, origin);
    const dl = await sb.storage.from("moduli").download(body.path);
    if (dl.error) return reply(404, { error: "file" }, origin);
    return new Response(dl.data, { status: 200, headers: { ...cors(origin), "Content-Type": dl.data.type || "application/octet-stream" } });
  }

  const form = await req.formData();
  const file = form.get("file");
  const month = String(form.get("month") || "");
  const child = String(form.get("child") || "");
  if (!(file instanceof File)) return reply(400, { error: "file" }, origin);
  if (!/^\d{4}-\d{2}-01$/.test(month) || !CHILDREN.has(child)) return reply(400, { error: "mese o figlio" }, origin);
  const mime = file.type || "application/octet-stream";
  if (!MIMES.has(mime) || file.size > 15 * 1024 * 1024) return reply(400, { error: "tipo o dimensione" }, origin);

  const { data: owner } = await sb.from("app_settings").select("user_id").limit(1).maybeSingle();
  if (!owner) return reply(500, { error: "proprietario" }, origin);
  const page = Math.max(1, Math.min(9, Number(form.get("page") || 1)));
  const safeName = (file.name || "modulo").replace(/[^\w.\-]+/g, "_").slice(-80);
  const path = `${owner.user_id}/${month.slice(0, 7)}/${child.split(" ")[0].toLowerCase()}-p${page}-${safeName}`;

  const up = await sb.storage.from("moduli").upload(path, file, { contentType: mime, upsert: false });
  if (up.error && !/exists/i.test(up.error.message)) return reply(500, { error: "upload", detail: up.error.message }, origin);

  const opt = (n: string) => { const v = form.get(n); return v ? String(v).slice(0, 300) : null; };
  const row = {
    user_id: owner.user_id, month, child, page, storage_path: path, filename: file.name || safeName, mime, size_bytes: file.size,
    status: opt("status") || "inviato", sent_on: opt("sent_on"), sent_to: opt("sent_to"), source: opt("source") || "bluewin",
    drive_url: opt("drive_url"), note: opt("note"),
  };
  const ins = await sb.from("visit_forms").upsert(row, { onConflict: "storage_path" }).select("id").single();
  if (ins.error) return reply(500, { error: "registro", detail: ins.error.message }, origin);
  return reply(200, { ok: true, id: ins.data.id, path }, origin);
});
