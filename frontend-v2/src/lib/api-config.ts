/**
 * API Configuration
 * 
 * In production, we use relative paths (/api) which are proxied by Nginx.
 * In development, we use the hardcoded localhost address of the FastAPI backend.
 */

const IS_PRODUCTION = process.env.NODE_ENV === 'production';

// The base URL defaults to the .env variable. 
// Fallback to /api for production or http://localhost:8100/api for local dev.
export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || (IS_PRODUCTION ? 'https://mits-chat-bot-backend.onrender.com/api' : 'http://localhost:8100/api');

export const getApiUrl = (endpoint: string) => {
  // Ensure the endpoint starts with a slash
  const path = endpoint.startsWith('/') ? endpoint : `/${endpoint}`;
  
  // If the endpoint already starts with /api (from legacy code), remove it to avoid /api/api
  const cleanPath = path.startsWith('/api') ? path.replace('/api', '') : path;
  
  return `${API_BASE_URL}${cleanPath}`;
};
