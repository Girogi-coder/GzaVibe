// npm install pg bcrypt dotenv
require('dotenv').config();
const { Pool } = require('pg');
const bcrypt = require('bcrypt');

const pool = new Pool({
  connectionString: process.env.DATABASE_URL, // e.g. postgres://myapp:changeme@localhost:5432/myapp
});

// --- Create a user with a hashed password ---
async function createUser(email, plainPassword) {
  const passwordHash = await bcrypt.hash(plainPassword, 12);
  const result = await pool.query(
    `INSERT INTO users (email, password_hash) VALUES ($1, $2) RETURNING id, email, created_at`,
    [email, passwordHash]
  );
  return result.rows[0];
}

// --- Verify login ---
async function verifyLogin(email, plainPassword) {
  const result = await pool.query(`SELECT * FROM users WHERE email = $1`, [email]);
  const user = result.rows[0];
  if (!user || !user.password_hash) return null;
  const match = await bcrypt.compare(plainPassword, user.password_hash);
  return match ? user : null;
}

// --- Store Google OAuth tokens after the OAuth consent flow ---
async function saveGoogleTokens(userId, { providerUserId, accessToken, refreshToken, scope, expiresAt }) {
  await pool.query(
    `INSERT INTO oauth_accounts (user_id, provider, provider_user_id, access_token, refresh_token, scope, expires_at)
     VALUES ($1, 'google', $2, $3, $4, $5, $6)
     ON CONFLICT (provider, provider_user_id)
     DO UPDATE SET access_token = $3, refresh_token = $4, scope = $5, expires_at = $6, updated_at = now()`,
    [userId, providerUserId, accessToken, refreshToken, scope, expiresAt]
  );
}

// --- Save a chat message ---
async function addMessage(sessionId, role, content) {
  await pool.query(
    `INSERT INTO chat_messages (session_id, role, content) VALUES ($1, $2, $3)`,
    [sessionId, role, content]
  );
}

module.exports = { createUser, verifyLogin, saveGoogleTokens, addMessage };
