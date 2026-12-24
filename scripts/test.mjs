import { spawnSync } from 'node:child_process'
import { backend, needPython, python } from './common.mjs'

needPython()
process.exit(spawnSync(python, ['-m', 'pytest', '-q', ...process.argv.slice(2)], { cwd: backend, stdio: 'inherit' }).status ?? 1)
