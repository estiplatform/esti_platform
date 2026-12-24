import { existsSync } from 'node:fs'
import { join } from 'node:path'

export const root = join(import.meta.dirname, '..')
export const backend = join(root, 'backend')
const win = process.platform === 'win32'
export const python = join(backend, '.venv', win ? 'Scripts/python.exe' : 'bin/python')

export function needPython() {
  if (existsSync(python)) return
  console.error('The backend is not installed yet. Run: npm install')
  process.exit(1)
}
