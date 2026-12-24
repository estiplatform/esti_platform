// Runs after `npm install`: gives the backend its own Python environment and creates .env.
import { spawnSync } from 'node:child_process'
import { copyFileSync, existsSync } from 'node:fs'
import { join } from 'node:path'
import { backend, python, root } from './common.mjs'

const run = (cmd, args) => spawnSync(cmd, args, { cwd: backend, stdio: 'inherit' }).status === 0

if (!existsSync(python)) {
  const found = ['python', 'python3'].find((p) => spawnSync(p, ['-c', 'import sys; sys.exit(sys.version_info < (3, 11))']).status === 0)
  if (!found) {
    console.error('Python 3.11 or newer is needed for the backend. Install it from https://www.python.org, then run npm install again.')
    process.exit(1)
  }
  if (!run(found, ['-m', 'venv', '.venv'])) process.exit(1)
}
console.log('Installing the backend packages. The first time takes a few minutes.')
if (!run(python, ['-m', 'pip', 'install', '-q', '--disable-pip-version-check', '-r', 'requirements.txt'])) process.exit(1)

if (!run(python, ['-m', 'app.embed'])) console.warn('The matching model could not be downloaded. Rates will be suggested by wording alone. Run npm install again to retry.')

const env = join(root, '.env')
if (!existsSync(env)) copyFileSync(join(root, '.env.example'), env)
console.log('Ready. Start it with: npm start')
