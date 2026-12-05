import "server-only";
import { neon } from "@neondatabase/serverless";

const url = process.env.DATABASE_URL;
if (!url) throw new Error("Falta DATABASE_URL (rol admin_app, permisos mínimos)");

export const sql = neon(url);
