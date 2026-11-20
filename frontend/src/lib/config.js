// Adresse de l'API. Le port 8000 est souvent pris (Docker, autres projets) : on utilise 8001 par défaut.
// Pour changer : créer frontend/.env avec VITE_API_URL=http://127.0.0.1:XXXX/api (et lancer uvicorn avec --port XXXX).
export const API_URL = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8001/api'
