import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    // During development, send API calls to the Flask server
    proxy: {
      '/api': 'http://127.0.0.1:5001'
    }
  },
  optimizeDeps: {
    include: ['prop-types']
  },
  define: {
    global: 'globalThis'
  },
  resolve: {
    alias: {
      'prop-types': 'prop-types/index.js'
    }
  }
})
