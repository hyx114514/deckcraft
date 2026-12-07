/**
 * Contract tests for the dsh plugin, run with `node dsh-plugin/test.mjs`.
 *
 * The harness supplies `@deepseek-ai/dsh-tools` and `@deepseek-ai/schemastery`,
 * so the plugin declares them as peers and must not vendor them. These tests
 * therefore need them resolvable — `npm install --no-save` in CI, or a dsh
 * profile that already has them.
 *
 * What is asserted here is the contract the harness validates at load:
 * schemastery config, defineTool compiles the parameter and output schemas,
 * `render` returns ContentBlock[], and `apply` registers under `ctx.tools`.
 * The pipeline is exercised for real when `python` is on PATH.
 */

import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync, existsSync, writeFileSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

// Cordis loads a plugin as a namespace, so mirror that here rather than
// inventing a default export the harness would never look for.
import * as plugin from './src/index.js'

const here = dirname(fileURLToPath(import.meta.url))
// Normally the repo root, so the pipeline tests can find run.py. When the tests
// run from an installed copy the parent is the profile's node_modules, so allow
// pointing at a checkout explicitly.
const repo = process.env.REQ2DECK_REPO || resolve(here, '..')

const failures = []

async function test(name, fn) {
  try {
    await fn()
    console.log(`ok   ${name}`)
  } catch (error) {
    failures.push({ name, error })
    console.log(`FAIL ${name}\n     ${error.message}`)
  }
}

function hasPython() {
  try {
    execFileSync('python', ['--version'], { stdio: 'ignore' })
    return true
  } catch {
    return false
  }
}

const registered = new Map()
const ctx = {
  tools: {
    register(definition) {
      registered.set(definition.name, definition)
      return () => registered.delete(definition.name)
    },
  },
}

function load(config) {
  registered.clear()
  plugin.apply(ctx, plugin.Config['~standard'].validate(config).value)
}

// ── module contract ────────────────────────────────────────────────────────

await test('exports the four names a Cordis plugin needs', () => {
  assert.equal(plugin.name, 'req2deck')
  assert.deepEqual(plugin.inject, ['tools'])
  assert.equal(typeof plugin.apply, 'function')
  assert.equal(typeof plugin.Config, 'function')
})

await test('Config is schemastery, so resolveConfig validates it', () => {
  const validate = plugin.Config['~standard'].validate
  assert.equal(typeof validate, 'function')

  const empty = validate({})
  assert.equal(empty.issues, undefined)
  assert.deepEqual(empty.value, {
    pythonDir: '', workspace: '', plannerCommand: '', python: '',
  })

  const given = validate({ pythonDir: 'x', python: 'python3' })
  assert.equal(given.value.pythonDir, 'x')
  assert.equal(given.value.python, 'python3')
  assert.equal(given.value.workspace, '')
})

await test('Config rejects a wrong type instead of passing it through', () => {
  const bad = plugin.Config['~standard'].validate({ pythonDir: 42 })
  assert.ok(bad.issues, 'expected validation issues for a numeric pythonDir')
})

// ── registration contract ──────────────────────────────────────────────────

await test('apply registers all six tools', () => {
  load({})
  assert.deepEqual([...registered.keys()].sort(),
    ['deck_build', 'deck_icons', 'deck_plan', 'deck_polish', 'deck_qa', 'deck_styles'])
})

await test('every tool declares an output schema and a render function', () => {
  for (const [name, definition] of registered) {
    assert.ok(definition.output?.schema, `${name} has no output schema`)
    assert.equal(typeof definition.output.render, 'function',
      `${name} has no render`)
    assert.equal(typeof definition.execute, 'function',
      `${name} has no execute`)
    assert.ok(definition.description.length > 40,
      `${name} description is too terse for the model`)
  }
})

await test('parameter schemas are valid JSON Schema objects', () => {
  for (const [name, definition] of registered) {
    assert.equal(definition.parameters.type, 'object', `${name} parameters`)
    assert.ok(definition.parameters.properties, `${name} properties`)
  }
})

await test('required parameters are marked required', () => {
  assert.deepEqual(registered.get('deck_plan').parameters.required, ['outline'])
  assert.deepEqual(registered.get('deck_build').parameters.required, ['specPath'])
  assert.deepEqual(registered.get('deck_qa').parameters.required, ['specPath'])
  assert.equal(registered.get('deck_icons').parameters.required, undefined)
})

// ── render contract: ContentBlock[] ────────────────────────────────────────

await test('render returns ContentBlock[] for each tool', () => {
  const cases = [
    ['deck_plan', { slides: 3, title: 'T', specPath: '/d.json', warnings: [] }],
    ['deck_plan', { slides: 1, title: 'T', specPath: '/d.json', warnings: ['w'] }],
    ['deck_build', { htmlPath: '/d.html', pptxPath: '/d.pptx', passed: true, report: 'PASS' }],
    ['deck_build', { htmlPath: '', pptxPath: '/d.pptx', passed: false, report: 'FAIL' }],
    ['deck_qa', { passed: true, report: 'PASS' }],
    ['deck_qa', { passed: false, report: 'FAIL' }],
    ['deck_icons', { names: ['chart-bar'] }],
    ['deck_icons', { names: [] }],
  ]
  for (const [name, value] of cases) {
    const blocks = registered.get(name).output.render({}, value)
    assert.ok(Array.isArray(blocks) && blocks.length > 0, `${name} blocks`)
    for (const block of blocks) {
      assert.equal(block.type, 'text', `${name} block type`)
      assert.equal(typeof block.text, 'string', `${name} block text`)
      assert.ok(block.text.length > 0, `${name} block is empty`)
    }
  }
})

// ── behaviour: path validation before spawning ─────────────────────────────

await test('deck_build refuses a spec that does not exist', async () => {
  await assert.rejects(
    () => registered.get('deck_build').execute({ specPath: 'no-such-deck.json' }, {}),
    /spec not found/,
  )
})

await test('deck_qa refuses a spec that does not exist', async () => {
  await assert.rejects(
    () => registered.get('deck_qa').execute(
      { specPath: 'no-such-deck.json', pptxPath: 'some.pptx' }, {}),
    /spec not found/,
  )
})

await test('deck_plan refuses an empty outline', async () => {
  await assert.rejects(
    () => registered.get('deck_plan').execute({ outline: '   ' }, {}),
    /outline is empty/,
  )
})

await test('useLlm without plannerCommand fails with an actionable message', async () => {
  load({ pythonDir: repo, python: 'python' })
  await assert.rejects(
    () => registered.get('deck_plan').execute({ outline: '# t', useLlm: true }, {}),
    /plannerCommand/,
  )
})

await test('a pythonDir without run.py fails with an actionable message', async () => {
  load({ pythonDir: tmpdir(), python: 'python' })
  await assert.rejects(
    () => registered.get('deck_icons').execute({ query: 'chart' }, {}),
    /no run\.py/,
  )
})

await test('deck_qa refuses to certify a spec without artefacts', async () => {
  load({ pythonDir: repo, python: 'python' })
  await assert.rejects(
    () => registered.get('deck_qa').execute({ specPath: 'deck.json' }, {}),
    /at least one of pptxPath or htmlPath/,
  )
})

// ── behaviour: the real pipeline, when python is available ─────────────────

if (hasPython()) {
  const work = mkdtempSync(join(tmpdir(), 'req2deck-test-'))
  load({ pythonDir: repo, python: 'python', workspace: work })

  const outline = [
    '# 季度复盘',
    '面向管理层',
    '',
    '## 业绩概览',
    '- 营收 4.2 亿，同比 +18%',
    '- 毛利率 31.5%，提升 2.1pt',
    '',
    '## 关键指标',
    '- 4.2亿 全年营收',
    '- 31.5% 毛利率',
    '- 96% 客户留存',
    '',
    '## 下一步',
    '### 渠道下沉',
    '### 产品组合优化',
    '',
    '## 谢谢',
  ].join('\n')

  let plan
  let built

  await test('deck_plan writes a spec and returns its path', async () => {
    plan = await registered.get('deck_plan').execute(
      { outline, out: 'deck.json', maxRepeats: 2, useLlm: false }, {})
    assert.ok(existsSync(plan.specPath), 'spec file was not written')
    assert.ok(plan.slides > 0)
    assert.deepEqual(plan.warnings, [])
  })

  await test('deck_build renders both artefacts and passes the gate', async () => {
    built = await registered.get('deck_build').execute(
      { specPath: plan.specPath, outDir: 'out', stem: 'deck' }, {})
    assert.equal(built.passed, true, built.report)
    assert.ok(existsSync(built.htmlPath), 'no html')
    assert.ok(existsSync(built.pptxPath), 'no pptx')
    assert.match(built.report, /aigc metadata/)
    assert.match(built.report, /aigc label/)
  })

  await test('deck_polish adds a note to every page', async () => {
    const polished = await registered.get('deck_polish').execute(
      { specPath: plan.specPath }, {})
    assert.equal(polished.slides, plan.slides)
    assert.equal(polished.notes, plan.slides, 'every page needs a note')
    const doc = JSON.parse(readFileSync(polished.specPath, 'utf8'))
    assert.ok(doc.slides.every((slide) => slide.notes))
  })

  await test('deck_qa re-checks artefacts on disk', async () => {
    const result = await registered.get('deck_qa').execute(
      { specPath: plan.specPath, pptxPath: built.pptxPath, htmlPath: built.htmlPath }, {})
    assert.equal(result.passed, true, result.report)
  })

  await test('deck_qa fails a spec/artefact mismatch instead of certifying it', async () => {
    const otherSpec = join(tmpdir(), `req2deck-other-${Date.now()}.json`)
    writeFileSync(otherSpec, JSON.stringify({
      meta: { title: 'different deck' },
      slides: [
        { layout: 'cover', title: 'different deck' },
        { layout: 'closing', title: '谢谢' },
      ],
    }), 'utf8')
    const result = await registered.get('deck_qa').execute(
      { specPath: otherSpec, pptxPath: built.pptxPath }, {})
    assert.equal(result.passed, false, 'a mismatched spec must not pass')
    assert.match(result.report, /page/i)
    rmSync(otherSpec, { force: true })
  })

  await test('a gate failure is a result, not a crash, and publishes nothing', async () => {
    const badSpec = join(work, 'overflow.json')
    writeFileSync(badSpec, JSON.stringify({
      meta: { title: 'overflow' },
      slides: [
        { layout: 'cover', title: 'overflow' },
        { layout: 'bullets', title: '太长', items: [{
          title: '这一条要点故意写得非常长，用来触发折行预算的截断。'.repeat(12) +
            '结尾带有 UNIQUE-TAIL 标记，它不应该被静默丢弃',
        }] },
        { layout: 'closing', title: '谢谢' },
      ],
    }), 'utf8')
    const result = await registered.get('deck_build').execute(
      { specPath: badSpec, outDir: 'bad-out', stem: 'deck' }, {})
    assert.equal(result.passed, false, 'a truncated deck must fail the gate')
    assert.match(result.report, /text overflow/i)
    assert.equal(existsSync(join(work, 'bad-out', 'deck.pptx')), false,
      'a failing deck must not be published')
  })

  await test('the default `python -m req2deck` path works when the package is installed',
    async () => {
      let installed = true
      try {
        execFileSync('python', ['-m', 'req2deck', 'icons', 'chart', '-n', '1'],
          { stdio: 'ignore' })
      } catch {
        installed = false
      }
      if (!installed) {
        console.log('     (skipped: the req2deck package is not installed for this python)')
        return
      }
      load({ pythonDir: '', python: 'python', workspace: work })
      const { names } = await registered.get('deck_icons').execute(
        { query: 'chart', limit: 3 }, {})
      assert.ok(names.length > 0, 'the module entry point returned no names')
    })

  await test('deck_icons matches on substring', async () => {
    const { names } = await registered.get('deck_icons').execute(
      { query: 'chart', limit: 5 }, {})
    assert.ok(names.length > 0)
    assert.ok(names.every((n) => n.includes('chart')))
  })

  await test('deck_styles lists the catalogue', async () => {
    const { styles } = await registered.get('deck_styles').execute({}, {})
    assert.ok(styles.length >= 10, `only ${styles.length} styles`)
    const ids = styles.map((s) => s.id)
    assert.ok(ids.includes('tech') && ids.includes('business'))
    assert.ok(styles.every((s) => s.label && s.use && ['light', 'dark'].includes(s.mode)))
  })

  await test('deck_plan writes the requested style into the spec', async () => {
    const styled = await registered.get('deck_plan').execute(
      { outline, out: 'styled.json', style: 'tech' }, {})
    const doc = JSON.parse(readFileSync(styled.specPath, 'utf8'))
    assert.deepEqual(doc.theme, { style: 'tech' })
  })

  await test('deck_build honours a style override', async () => {
    const styled = await registered.get('deck_build').execute(
      { specPath: plan.specPath, outDir: 'styled-out', stem: 'deck', style: 'tech' }, {})
    assert.equal(styled.passed, true, styled.report)
    const html = readFileSync(styled.htmlPath, 'utf8')
    // graphite-cyan is a dark palette; the page background token must be dark.
    assert.match(html, /#0[dD]1117/, 'the tech palette did not reach the HTML')
  })

  rmSync(work, { recursive: true, force: true })
} else {
  console.log('skip the live-pipeline tests (python is not on PATH)')
}

if (failures.length > 0) {
  console.log(`\n${failures.length} test(s) failed`)
  process.exitCode = 1
} else {
  console.log('\nall tests passed')
}
