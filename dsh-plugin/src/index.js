/**
 * req2deck for the DeepSeek Harness.
 *
 * Registers four tools that shell out to the Python pipeline. The plugin owns
 * no layout logic: it validates paths, spawns the CLI, and turns the JSON the
 * CLI prints into model-visible text. That keeps one implementation of the
 * deck rules and lets the Python side be tested on its own.
 *
 * @module req2deck-dsh
 */

import { execFile, spawn } from 'node:child_process'
import { existsSync, mkdirSync, renameSync, rmSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import z from '@deepseek-ai/schemastery'
import { defineTool } from '@deepseek-ai/dsh-tools'

/** Stable Loader identity. */
export const name = 'req2deck'

/** Services this plugin needs before it can register tools. */
export const inject = ['tools']

/** Validated plugin configuration. */
export const Config = z.object({
  /** Checkout holding run.py. Empty means use the pip-installed module. */
  pythonDir: z.string().default(''),
  /** Base directory for relative tool paths. Empty means the session cwd. */
  workspace: z.string().default(''),
  /** Shell command that turns a requirement into deck JSON, for deck_plan useLlm. */
  plannerCommand: z.string().default(''),
  /** Interpreter to run. Empty means REQ2DECK_PYTHON, then `python`. */
  python: z.string().default(''),
})

/** Planning may call an LLM, so it gets a longer budget than a build. */
const PLAN_TIMEOUT_MS = 10 * 60 * 1000
const BUILD_TIMEOUT_MS = 5 * 60 * 1000
const ICON_TIMEOUT_MS = 60 * 1000

// The harness treats a parameter `default` as an annotation: it is copied into
// the JSON Schema for the model to read but never applied to the arguments. So
// the defaults below are also applied here, at the point of use.
const DEFAULT_SPEC = 'deck.json'
const DEFAULT_OUT_DIR = 'out'
const DEFAULT_STEM = 'deck'
const DEFAULT_MAX_REPEATS = 2
const DEFAULT_ICON_LIMIT = 40

/** Turn a CLI JSON summary line into an object, or fail with the raw line. */
function parseJsonLine(stdout, verb) {
  const line = stdout.trim()
  if (line === '') throw new Error(`req2deck ${verb} printed no summary`)
  try {
    return JSON.parse(line)
  } catch {
    throw new Error(`req2deck ${verb} printed a non-JSON summary: ${line.slice(0, 400)}`)
  }
}

/**
 * Resolve how to invoke the pipeline: a checkout's run.py when configured,
 * otherwise the installed `req2deck` module.
 * @param config - resolved plugin configuration.
 * @returns the interpreter and the argument prefix.
 */
function invocation(config) {
  const python = config.python || process.env.REQ2DECK_PYTHON || 'python'
  if (config.pythonDir) {
    const dir = resolve(config.pythonDir)
    const runner = join(dir, 'run.py')
    if (!existsSync(runner)) {
      throw new Error(`no run.py in pythonDir ${dir}. Point it at the req2deck checkout.`)
    }
    return { python, prefix: [runner] }
  }
  return { python, prefix: ['-m', 'req2deck'] }
}

/**
 * Turn a missing engine into an instruction. The interpreter's own traceback
 * names nothing the user can act on, and the tool result is the only place
 * they will see it.
 * @param detail - the child process's stderr or stdout.
 * @returns a sentence to append, or an empty string when it does not apply.
 */
function engineHint(detail) {
  if (/No module named ['"]?req2deck\.__main__/.test(detail)) {
    return '\n\nThe req2deck package is installed but has no `__main__` entry point,'
      + ' so `python -m req2deck` cannot start it. Upgrade it with `pip install -U req2deck`.'
  }
  if (/No module named ['"]?req2deck/.test(detail)) {
    return '\n\nThe req2deck Python package is not installed for this interpreter.'
      + ' Run `pip install req2deck`, or set pythonDir to a checkout that holds run.py.'
  }
  return ''
}

/**
 * Run the CLI and resolve with stdout. A gate failure is a result, not a
 * crash: the CLI prints its JSON report and exits 1 on purpose, so callers get
 * that report instead of an exception.
 * @param call - interpreter and argument prefix.
 * @param args - CLI arguments.
 * @param timeoutMs - cooperative budget.
 * @param cwd - working directory for relative paths.
 * @returns stdout, stderr and the exit code.
 */
function runCli(call, args, timeoutMs, cwd) {
  return new Promise((resolvePromise, reject) => {
    execFile(
      call.python,
      [...call.prefix, ...args],
      { cwd, timeout: timeoutMs, maxBuffer: 32 * 1024 * 1024, windowsHide: true },
      (error, stdout, stderr) => {
        const out = String(stdout ?? '')
        const err = String(stderr ?? '')
        if (error) {
          const code = typeof error.code === 'number' ? error.code : null
          // Exit 1 with output on stdout is "the gate said no": the CLI prints
          // its report (or its JSON summary) and signals failure through the
          // exit code. A traceback on stderr is still a crash.
          const reported = out.trim() !== ''
            && !/Traceback \(most recent call last\)/.test(err)
          if (code === 1 && reported) {
            resolvePromise({ stdout: out, stderr: err, code })
            return
          }
          const detail = err.trim() || out.trim() || error.message
          reject(new Error(`req2deck exited with ${error.code ?? 'an error'}: ${detail}${engineHint(detail)}`))
          return
        }
        resolvePromise({ stdout: out, stderr: err, code: 0 })
      },
    )
  })
}

/**
 * Feed a document to the CLI on stdin, so the outline never touches the disk.
 * @param call - interpreter and argument prefix.
 * @param args - CLI arguments.
 * @param input - bytes for stdin.
 * @param timeoutMs - cooperative budget.
 * @param cwd - working directory for relative paths.
 * @returns stdout and stderr.
 */
function runWithStdin(call, args, input, timeoutMs, cwd) {
  return new Promise((resolvePromise, reject) => {
    const child = spawn(
      call.python,
      [...call.prefix, ...args],
      { cwd, windowsHide: true },
    )
    let stdout = ''
    let stderr = ''
    const timer = setTimeout(() => {
      child.kill()
      reject(new Error(`req2deck plan timed out after ${timeoutMs}ms`))
    }, timeoutMs)

    child.stdout.on('data', (chunk) => { stdout += chunk })
    child.stderr.on('data', (chunk) => { stderr += chunk })
    child.on('error', (error) => {
      clearTimeout(timer)
      reject(new Error(`failed to start ${call.python}: ${error.message}`))
    })
    child.on('close', (code) => {
      clearTimeout(timer)
      if (code === 0) {
        resolvePromise({ stdout, stderr })
        return
      }
      const detail = stderr.trim() || stdout.trim() || `exit code ${code}`
      reject(new Error(`req2deck plan failed: ${detail}${engineHint(detail)}`))
    })

    child.stdin.on('error', () => {})
    child.stdin.end(input, 'utf8')
  })
}

/**
 * Register the req2deck tools.
 * @param ctx - agent-scoped services.
 * @param config - resolved plugin configuration.
 */
export function apply(ctx, config) {
  const root = config.workspace || process.cwd()

  ctx.tools.register(defineTool({
    name: 'deck_plan',
    description:
      'Turn a requirement or markdown outline into a deck specification (JSON) for req2deck. ' +
      'Call this first. The outline uses markdown headings for pages, "- " bullets for content, ' +
      'and "## 谢谢" for a closing page. Pass useLlm=true to have the configured planner command ' +
      'model the outline into richer layouts; without it a deterministic parser runs offline. ' +
      'Returns the spec path, which deck_build then consumes.',
    parameters: {
      outline: {
        type: 'string',
        required: true,
        description: 'The requirement or markdown outline to base the deck on.',
      },
      title: {
        type: 'string',
        description: 'Deck title. Defaults to the first heading of the outline.',
      },
      out: {
        type: 'string',
        description: 'Where to write the spec JSON. Relative paths use the workspace root.',
        default: 'deck.json',
      },
      maxRepeats: {
        type: 'integer',
        description:
          'How many times one body layout may repeat. Lower values force more visual variety.',
        default: 2,
      },
      useLlm: {
        type: 'boolean',
        description:
          'Route the outline through the external planner command instead of the offline parser.',
        default: false,
      },
      style: {
        type: 'string',
        description:
          'Visual style id from deck_styles, for example "business", "tech" or "minimal". ' +
          'Omit for the default academic palette.',
      },
      graphics: {
        type: 'boolean',
        description:
          'Add topic-matched vector ornaments to each page. Defaults to true; pass false for a bare deck.',
      },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          specPath: { type: 'string', required: true },
          title: { type: 'string', required: true },
          slides: { type: 'integer', required: true },
          warnings: { type: 'array', required: true, items: { type: 'string' } },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: `Planned ${value.slides} slide(s) for "${value.title}" -> ${value.specPath}` +
          (value.warnings.length > 0 ? `\n\nWarnings:\n${value.warnings.join('\n')}` : '') +
          '\n\nNext: call deck_build with this specPath.',
      }],
    },
    async execute(args) {
      if (!args.outline.trim()) throw new Error('outline is empty')
      const specPath = resolve(root, args.out || DEFAULT_SPEC)
      const maxRepeats = args.maxRepeats ?? DEFAULT_MAX_REPEATS
      const cliArgs = ['plan', '-', '-o', specPath, '-j',
        '--max-repeats', String(maxRepeats)]
      if (args.title) cliArgs.push('--title', args.title)
      if (args.style) cliArgs.push('--style', args.style)
      if (args.graphics === false) cliArgs.push('--graphics', 'off')
      if (args.useLlm) {
        if (!config.plannerCommand) {
          throw new Error('useLlm=true needs plannerCommand in the req2deck plugin config')
        }
        cliArgs.push('--command', config.plannerCommand)
      }

      const { stdout } = await runWithStdin(
        invocation(config), cliArgs, args.outline, PLAN_TIMEOUT_MS, root)
      const summary = parseJsonLine(stdout, 'plan')
      return {
        specPath: summary.specPath || specPath,
        title: summary.title || '',
        slides: summary.slides ?? 0,
        warnings: Array.isArray(summary.warnings) ? summary.warnings : [],
      }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'deck_build',
    description:
      'Render a req2deck specification into an HTML preview and a PPTX deck in one pass. ' +
      'Both artefacts come from the same layout geometry, so the HTML is exactly the deck. ' +
      'Every deck passes a quality gate: layout variety, legible type, no text overflow, ' +
      'explicit table borders, and the required AI-generated-content label plus metadata. ' +
      'Returns the artefact paths and the gate report.',
    parameters: {
      specPath: {
        type: 'string',
        required: true,
        description: 'Spec JSON produced by deck_plan, or hand-written in the same shape.',
      },
      outDir: {
        type: 'string',
        description: 'Output directory. Relative paths use the workspace root.',
        default: 'out',
      },
      stem: {
        type: 'string',
        description: 'Base filename for the artefacts, without extension.',
        default: 'deck',
      },
      pptxOnly: {
        type: 'boolean',
        description: 'Skip the HTML preview and write only the PPTX.',
        default: false,
      },
      strict: {
        type: 'boolean',
        description: 'Fail on an invalid spec instead of repairing it in place.',
        default: false,
      },
      style: {
        type: 'string',
        description:
          'Override the spec visual style for this build, for example "tech". ' +
          'Use deck_styles to list the ids.',
      },
      graphics: {
        type: 'boolean',
        description:
          'Override the spec ornament setting: false renders a bare deck without page graphics.',
      },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          htmlPath: { type: 'string', required: true },
          pptxPath: { type: 'string', required: true },
          passed: { type: 'boolean', required: true },
          report: { type: 'string', required: true },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: (value.passed ? 'Gate passed. ' : 'Gate reported problems. ') +
          `PPTX: ${value.pptxPath}` +
          (value.htmlPath ? `\nHTML: ${value.htmlPath}` : '') +
          `\n\n${value.report}`,
      }],
    },
    async execute(args) {
      const specPath = resolve(root, args.specPath)
      const outDir = resolve(root, args.outDir || DEFAULT_OUT_DIR)
      if (!existsSync(specPath)) throw new Error(`spec not found: ${specPath}`)

      const stem = args.stem || DEFAULT_STEM
      // Render into a staging directory first: a deck that fails the gate must
      // not appear at the path the caller asked for.
      const stage = join(outDir, `.pending-${Date.now().toString(36)}`)
      const cliArgs = ['build', specPath, '-o', stage, '--stem', stem, '-j']
      if (args.pptxOnly) cliArgs.push('--no-html')
      if (args.strict) cliArgs.push('--strict')
      if (args.style) cliArgs.push('--style', args.style)
      if (args.graphics === false) cliArgs.push('--graphics', 'off')

      const { stdout } = await runCli(invocation(config), cliArgs, BUILD_TIMEOUT_MS, root)
      const summary = parseJsonLine(stdout, 'build')
      const passed = summary.passed === true

      if (!passed) {
        return {
          htmlPath: '',
          pptxPath: '',
          passed: false,
          report: String(summary.report ?? '') +
            `\n\nArtifacts were withheld in ${stage} because the gate failed.`,
        }
      }

      mkdirSync(outDir, { recursive: true })
      const publish = (file) => {
        if (!file) return ''
        const target = join(outDir, file.split(/[\\/]/).pop())
        renameSync(file, target)
        return target
      }
      const htmlPath = publish(summary.htmlPath)
      const pptxPath = publish(summary.pptxPath)
      rmSync(stage, { recursive: true, force: true })

      return {
        htmlPath,
        pptxPath,
        passed: true,
        report: String(summary.report ?? ''),
      }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'deck_qa',
    description:
      'Re-run the req2deck quality gate against artefacts already on disk, without ' +
      'regenerating them. Use it after editing a deck by hand or to confirm what shipped. ' +
      'Checks: canvas bounds, text overflow, minimum legible size, layout variety, icon ' +
      'resolution, table borders, ZIP integrity, and the AI-generated-content label and metadata.',
    parameters: {
      specPath: {
        type: 'string',
        required: true,
        description: 'Spec JSON the artefacts were built from.',
      },
      pptxPath: {
        type: 'string',
        description: 'PPTX to inspect. Relative paths use the workspace root.',
      },
      htmlPath: {
        type: 'string',
        description: 'HTML to inspect. Relative paths use the workspace root.',
      },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          passed: { type: 'boolean', required: true },
          report: { type: 'string', required: true },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: (value.passed ? 'Gate passed.\n\n' : 'Gate reported problems.\n\n') + value.report,
      }],
    },
    async execute(args) {
      if (!args.pptxPath && !args.htmlPath) {
        throw new Error('deck_qa needs at least one of pptxPath or htmlPath: '
          + 'it verifies artefacts against the spec, so the spec alone proves nothing')
      }
      const specPath = resolve(root, args.specPath)
      if (!existsSync(specPath)) throw new Error(`spec not found: ${specPath}`)

      const cliArgs = ['qa', specPath]
      if (args.pptxPath) cliArgs.push('--pptx', resolve(root, args.pptxPath))
      if (args.htmlPath) cliArgs.push('--html', resolve(root, args.htmlPath))

      // `qa` writes the report to stdout and signals a failing gate through
      // exit code 1, so both outcomes carry a readable report.
      const { stdout, stderr, code } = await runCli(
        invocation(config), cliArgs, BUILD_TIMEOUT_MS, root)
      const report = stdout.trim()
      if (!report) {
        throw new Error(`req2deck qa produced no report: ${stderr.trim() || `exit code ${code}`}`)
      }
      return { passed: code === 0, report }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'deck_styles',
    description:
      'List the visual styles a deck can use: palette, light or dark, and what each suits. ' +
      'Call it when the user asks for a look ("tech", "minimal", "warm", "black and white") ' +
      'and pass the chosen id to deck_plan or deck_build as style.',
    parameters: {},
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          styles: {
            type: 'array',
            required: true,
            items: {
              type: 'object',
              additionalProperties: false,
              properties: {
                id: { type: 'string', required: true },
                label: { type: 'string', required: true },
                labelEn: { type: 'string', required: true },
                use: { type: 'string', required: true },
                mode: { type: 'string', required: true },
              },
            },
          },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: value.styles
          .map((s) => `${s.id} — ${s.label} (${s.mode}): ${s.use}`)
          .join('\n'),
      }],
    },
    async execute() {
      const { stdout } = await runCli(invocation(config), ['styles', '-j'], ICON_TIMEOUT_MS, root)
      const summary = parseJsonLine(stdout, 'styles')
      return {
        styles: (summary.styles || []).map((s) => ({
          id: s.id,
          label: s.label,
          labelEn: s.labelEn || '',
          use: s.use || '',
          mode: s.mode || '',
        })),
      }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'deck_polish',
    description:
      'Add speaker notes to every page, and per-page takeaways when a model command is configured. ' +
      'Notes are built from the page text; useLlm=true asks plannerCommand for a one-line takeaway ' +
      'and a short script per page. Writes a new spec that deck_build then consumes.',
    parameters: {
      specPath: {
        type: 'string',
        required: true,
        description: 'Spec JSON produced by deck_plan.',
      },
      out: {
        type: 'string',
        description: 'Where to write the polished spec. Defaults beside the input.',
      },
      useLlm: {
        type: 'boolean',
        description: 'Ask plannerCommand for takeaways and notes instead of restating the page.',
        default: false,
      },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          specPath: { type: 'string', required: true },
          slides: { type: 'integer', required: true },
          notes: { type: 'integer', required: true },
          takeaways: { type: 'integer', required: true },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: `Polished ${value.slides} slide(s): ${value.notes} note(s), ` +
          `${value.takeaways} takeaway(s) -> ${value.specPath}\n\nNext: deck_build with this specPath.`,
      }],
    },
    async execute(args) {
      const specPath = resolve(root, args.specPath)
      if (!existsSync(specPath)) throw new Error(`spec not found: ${specPath}`)
      const out = resolve(root, args.out || specPath.replace(/\.json$/i, '') + '.polished.json')
      const cliArgs = ['polish', specPath, '-o', out, '-j']
      if (args.useLlm) {
        if (!config.plannerCommand) {
          throw new Error('useLlm=true needs plannerCommand in the req2deck plugin config')
        }
        cliArgs.push('--command', config.plannerCommand)
      }
      const { stdout } = await runCli(invocation(config), cliArgs, BUILD_TIMEOUT_MS, root)
      const summary = parseJsonLine(stdout, 'polish')
      return {
        specPath: summary.specPath || out,
        slides: summary.slides ?? 0,
        notes: summary.notes ?? 0,
        takeaways: summary.takeaways ?? 0,
      }
    },
  }))

  ctx.tools.register(defineTool({
    name: 'deck_icons',
    description:
      'Search the bundled Lucide icon set by name. Use it before writing a spec by hand, ' +
      'because layouts reject an icon name that does not resolve. Returns matching names, ' +
      'which go straight into an item as {"icon": "<name>"}.',
    parameters: {
      query: {
        type: 'string',
        description: 'Substring to match, for example "chart" or "shield". Omit to list the start of the set.',
      },
      limit: {
        type: 'integer',
        description: 'Maximum names to return.',
        default: 40,
      },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          names: { type: 'array', required: true, items: { type: 'string' } },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: value.names.length
          ? value.names.join('\n')
          : 'No icon matched. Try a broader substring.',
      }],
    },
    async execute(args) {
      const cliArgs = ['icons']
      if (args.query) cliArgs.push(args.query)
      cliArgs.push('-n', String(args.limit ?? DEFAULT_ICON_LIMIT))
      const { stdout } = await runCli(invocation(config), cliArgs, ICON_TIMEOUT_MS, root)
      return { names: stdout.split('\n').map((line) => line.trim()).filter(Boolean) }
    },
  }))
}
