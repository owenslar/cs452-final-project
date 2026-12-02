import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    host: 'localhost', // local only, like the API and Neo4j
    port: 5173,
    strictPort: true,  // the API's CORS only allows :5173, so fail loudly instead of moving ports
  },
  test: {
    environment: 'node', // tests cover pure logic (graph.ts, explain.ts, api.ts)
    passWithNoTests: true,
  },
})
