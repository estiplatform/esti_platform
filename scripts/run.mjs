// Starts the local AI (if present), the backend and, in dev, the frontend. Ctrl+C stops all of them.
import { spawn, spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { connect } from 'node:net'
import { join } from 'node:path'
import { backend, needPython, python, root } from './common.mjs'

needPython()
const dev = process.argv[2] === 'dev'
const envFile = join(root, '.env')
if (existsSync(envFile)) process.loadEnvFile(envFile)

const API = 8020, WEB = 5173, AI = 11435
const children = []
let stopping = false

const inUse = (port) => new Promise((done) => {
  const s = connect(port, '127.0.0.1')
  s.once('connect', () => { s.destroy(); done(true) })
  s.once('error', () => done(false))
})

function stop(code = 0) {
  if (stopping) return
  stopping = true
  for (const c of children) {
    if (c.exitCode !== null) continue
    if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(c.pid), '/t', '/f'], { stdio: 'ignore' })
    else c.kill()
  }
  process.exit(code)
}

function start(name, cmd, args, { needed = true, ...options } = {}) {
  const c = spawn(cmd, args, { stdio: 'inherit', ...options })
  children.push(c)
  const ended = (why) => {
    if (stopping) return
    console.error(`The ${name} stopped (${why}).`)
    if (needed) stop(1)
  }
  c.once('error', (e) => ended(e.message))
  c.once('exit', (code) => ended(`code ${code}`))
}

process.on('SIGINT', () => stop())
process.on('SIGTERM', () => stop())

for (const port of dev ? [API, WEB] : [API]) {
  if (await inUse(port)) {
    console.error(`Port ${port} is already in use. Esti may already be running: http://localhost:${port}`)
    process.exit(1)
  }
}

const ollama = join(root, '.tools', 'ollama', 'ollama.exe')
if (existsSync(ollama) && !(await inUse(AI))) {
  start('local AI', ollama, ['serve'], {
    needed: false, stdio: 'ignore',
    env: { ...process.env, OLLAMA_MODELS: join(root, '.tools', 'models'), OLLAMA_HOST: `127.0.0.1:${AI}` },
  })
}

start('backend', python, ['-m', 'uvicorn', 'app.main:app', '--port', String(API), '--log-level', 'warning',
  ...(dev ? ['--reload', '--reload-dir', 'app'] : [])], { cwd: backend })
if (dev) {
  start('frontend', process.execPath, [join(root, 'node_modules', 'vite', 'bin', 'vite.js'), '--host', '127.0.0.1', '--port', String(WEB), '--strictPort', '--logLevel', 'warn'],
    { cwd: join(root, 'frontend') })
}

const port = dev ? WEB : API
for (let i = 0; i < 120 && !((await inUse(API)) && (await inUse(port))); i++) await new Promise((r) => setTimeout(r, 500))
if (await inUse(API)) console.log(`\n  Esti is running: http://127.0.0.1:${port}\n  Press Ctrl+C to stop.\n`)
else {
  console.error('The backend did not start within a minute.')
  stop(1)
}
