import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import './index.css'
import { Toasts } from './ui'

const client = new QueryClient({ defaultOptions: { queries: { staleTime: 2000, retry: 1 } } })
createRoot(document.getElementById('root')!).render(<StrictMode><QueryClientProvider client={client}><Toasts><BrowserRouter><App /></BrowserRouter></Toasts></QueryClientProvider></StrictMode>)
