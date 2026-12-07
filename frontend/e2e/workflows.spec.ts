import { randomUUID } from 'node:crypto'
import { buffer } from 'node:stream/consumers'
import { parse } from 'csv-parse/sync'
import type { QuestionInput } from '../src/api/types.ts'
import { test, expect, allQuestionTypes, validAnswers } from './fixtures.ts'

test('create, validate, publish and answer a form through the UI', async ({ page, api }) => {
  await page.goto('/forms')
  await page.getByRole('button', { name: '+ Новая форма' }).click()
  await expect(page.getByPlaceholder('Название формы')).toHaveValue('Новая форма')
  await page.getByPlaceholder('Название формы').fill('')
  await page.getByRole('button', { name: 'Опубликовать ↗' }).click()
  await expect(page.locator('#form-title-error')).toHaveText('Укажите название формы')
  await expect(page.getByText('Добавьте хотя бы один вопрос')).toBeVisible()
  await page.getByPlaceholder('Название формы').fill('Опрос для автоматического теста')
  await page.getByRole('button', { name: '+ Добавить вопрос' }).click()
  const question = page.getByRole('article', { name: 'Вопрос 1' })
  await expect(question.getByRole('alert')).toHaveText('Заполните текст вопроса')
  await question.getByPlaceholder('Напишите вопрос').fill('Ваш комментарий')
  await question.getByRole('checkbox', { name: 'Обязательный вопрос' }).check()
  await expect(question.getByRole('alert')).toHaveCount(0)
  const oneResponseSetting = page.getByRole('checkbox', { name: 'Один ответ с браузера' })
  await expect(oneResponseSetting).not.toBeChecked()
  await oneResponseSetting.check()
  await page.getByRole('button', { name: 'Опубликовать ↗' }).click()
  await expect(page.getByText('Форма опубликована', { exact: true })).toBeVisible()
  const publicPath = await page.locator('.link-card code').innerText()
  await page.goto(publicPath)
  await page.getByRole('button', { name: 'Отправить ответы' }).click()
  await expect(page.getByRole('region', { name: 'Ваш комментарий' }).getByRole('alert')).toHaveText('Ответьте на этот обязательный вопрос')
  await page.getByRole('textbox', { name: 'Ваш комментарий' }).fill('Ответ из браузера')
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.getByRole('button', { name: 'Отправить ответы' }).click()
  await expect(page.getByRole('heading', { name: 'Спасибо за ответ' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Вы уже ответили' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Отправить ответы' })).toHaveCount(0)
  const forms = await api.json<{ items: { id: string }[] }>(await page.request.get('/api/v1/forms?archived=false'))
  const submissions = await api.submissions(forms.items[0].id)
  expect(submissions.total).toBe(1)
})

test('validation stays under each answer type and clears independently', async ({ page, api }) => {
  const form = await api.publish(await api.createDraft('Типы ответов'))
  await page.goto(`/f/${form.slug}`)
  await page.getByRole('button', { name: 'Отправить ответы' }).click()
  await expect(page.locator('.public-question.has-errors')).toHaveCount(4)
  await expect(page.locator('.inline-error')).toHaveCount(0)
  await page.getByRole('textbox', { name: 'Комментарий' }).fill('Текст')
  await expect(page.getByRole('region', { name: 'Комментарий' }).getByRole('alert')).toHaveCount(0)
  await page.getByRole('radiogroup', { name: 'Один вариант' }).getByRole('radio', { name: 'Да' }).check()
  await page.getByRole('group', { name: 'Несколько вариантов' }).locator('label').filter({ hasText: 'Поиск' }).click()
  await page.getByRole('radiogroup', { name: 'Оценка' }).getByRole('button', { name: '0', exact: true }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.getByPlaceholder('Как к вам обращаться').fill('Тестовый респондент')
  await page.getByRole('button', { name: 'Отправить ответы' }).click()
  await expect(page.getByRole('heading', { name: 'Спасибо за ответ' })).toBeVisible()
  const submissions = await api.submissions(form.id)
  expect(submissions.total).toBe(1)
  const saved = await api.submission(form.id, submissions.items[0].id)
  expect(saved.respondent_name).toBe('Тестовый респондент')
  expect(saved.answers).toHaveLength(4)
  expect(saved.answers.find(answer => answer.question_type === 'rating')?.rating_value).toBe(0)
  await page.reload()
  await expect(page.getByRole('button', { name: 'Отправить ответы' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Вы уже ответили' })).toHaveCount(0)
})

test('adding questions creates default edges from the previous question', async ({ page, api }) => {
  await page.goto('/forms')
  await page.getByRole('button', { name: '+ Новая форма' }).click()
  await expect(page).toHaveURL(/\/forms\/[^/]+\/edit$/)
  const formId = new URL(page.url()).pathname.split('/')[2]
  await page.getByPlaceholder('Название формы').fill('Последовательный опрос')
  await page.getByRole('button', { name: '+ Добавить вопрос' }).click()
  await page.getByRole('article', { name: 'Вопрос 1' }).getByPlaceholder('Напишите вопрос').fill('Первый')
  await page.getByRole('button', { name: '+ Добавить вопрос' }).click()
  await page.getByRole('article', { name: 'Вопрос 2' }).getByPlaceholder('Напишите вопрос').fill('Второй')
  await page.getByRole('button', { name: 'Граф', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Отсоединить связь default' })).toHaveCount(1)
  await page.getByRole('button', { name: '+ Добавить вопрос' }).click()
  await expect(page.getByRole('button', { name: 'Отсоединить связь default' })).toHaveCount(2)
  await page.getByRole('article', { name: 'Вопрос 3' }).getByPlaceholder('Напишите вопрос').fill('Третий')
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(page.getByText('Сохранено', { exact: true })).toBeVisible()
  const saved = await api.get(formId)
  expect(saved.flow.steps).toEqual([
    { source: saved.questions[0].id, default_target: saved.questions[1].id, rules: [] },
    { source: saved.questions[1].id, default_target: saved.questions[2].id, rules: [] },
  ])
  await page.getByRole('button', { name: 'Список', exact: true }).click()
  await page.getByRole('article', { name: 'Вопрос 3' }).getByRole('button', { name: 'Переместить вопрос вверх' }).click()
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(page.getByText('Сохранено', { exact: true })).toBeVisible()
  const reordered = await api.get(formId)
  expect(reordered.questions.map(question => question.title)).toEqual(['Первый', 'Третий', 'Второй'])
  expect(reordered.flow.steps).toEqual([
    { source: reordered.questions[0].id, default_target: reordered.questions[1].id, rules: [] },
    { source: reordered.questions[1].id, default_target: reordered.questions[2].id, rules: [] },
  ])
  await page.getByRole('article', { name: 'Вопрос 2' }).getByRole('button', { name: 'Переместить вопрос вниз' }).click()
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(page.getByText('Сохранено', { exact: true })).toBeVisible()
  await expect.poll(async () => (await api.get(formId)).questions.map(question => question.title)).toEqual(['Первый', 'Второй', 'Третий'])
  const restored = await api.get(formId)
  expect(restored.questions.map(question => question.title)).toEqual(['Первый', 'Второй', 'Третий'])
  expect(restored.flow.steps).toEqual([
    { source: restored.questions[0].id, default_target: restored.questions[1].id, rules: [] },
    { source: restored.questions[1].id, default_target: restored.questions[2].id, rules: [] },
  ])
})

test('moving branched questions does not create a backward transition', async ({ page, api }) => {
  const choiceId = randomUUID()
  const yesOption = randomUUID()
  const noOption = randomUUID()
  const middleId = randomUUID()
  const lastId = randomUUID()
  const form = await api.createDraft('Ветвление и порядок', [
    { id: choiceId, type: 'single_choice', title: 'Выбор', required: true, options: [{ id: yesOption, label: 'Да' }, { id: noOption, label: 'Нет' }], rating_min: null, rating_max: null },
    { id: middleId, type: 'text', title: 'Средний', required: false, options: [], rating_min: null, rating_max: null },
    { id: lastId, type: 'text', title: 'Последний', required: false, options: [], rating_min: null, rating_max: null },
  ], {
    steps: [
      { source: choiceId, default_target: null, rules: [
        { id: randomUUID(), kind: 'option', option_id: yesOption, target: middleId },
        { id: randomUUID(), kind: 'option', option_id: noOption, target: lastId },
      ] },
      { source: middleId, default_target: lastId, rules: [] },
    ],
    layout: {},
  })
  await page.goto(`/forms/${form.id}/edit`)
  await page.getByRole('article', { name: 'Вопрос 3' }).getByRole('button', { name: 'Переместить вопрос вверх' }).click()
  await expect(page.getByRole('alert', { name: 'Проверьте переходы графа' })).toContainText('Сначала измените переходы графа: перестановка сделает связь обратной.')
  await expect(page.locator('.editor-toolbar')).not.toContainText('перестановка сделает связь обратной')
  await page.getByRole('button', { name: 'Список', exact: true }).click()
  await expect(page.getByRole('article', { name: 'Вопрос 2' }).getByPlaceholder('Напишите вопрос')).toHaveValue('Средний')
  await expect(page.getByRole('article', { name: 'Вопрос 3' }).getByPlaceholder('Напишите вопрос')).toHaveValue('Последний')
})

test('unreachable questions are explained above the graph and clear after connecting them', async ({ page, api }) => {
  const firstId = randomUUID()
  const secondId = randomUUID()
  const thirdId = randomUUID()
  const form = await api.createDraft('Проверка достижимости', [
    { id: firstId, type: 'text', title: 'Первый', required: true, options: [], rating_min: null, rating_max: null },
    { id: secondId, type: 'text', title: 'Второй', required: true, options: [], rating_min: null, rating_max: null },
    { id: thirdId, type: 'text', title: 'Третий', required: true, options: [], rating_min: null, rating_max: null },
  ], { steps: [{ source: firstId, default_target: secondId, rules: [] }], layout: {} })
  await page.goto(`/forms/${form.id}/edit`)
  await page.getByRole('button', { name: 'Опубликовать ↗' }).click()
  const alert = page.getByRole('alert', { name: 'Не все вопросы доступны' })
  await expect(alert).toBeVisible()
  await expect(alert).toContainText('№3 · Третий')
  await expect(page.locator('.editor-toolbar')).not.toContainText('Некоторые вопросы недостижимы')
  const alertBounds = await alert.boundingBox()
  const canvasBounds = await page.locator('.graph-canvas').boundingBox()
  expect(alertBounds).not.toBeNull()
  expect(canvasBounds).not.toBeNull()
  expect(alertBounds!.y + alertBounds!.height).toBeLessThan(canvasBounds!.y)
  await page.setViewportSize({ width: 390, height: 844 })
  const narrowBounds = await alert.boundingBox()
  expect(narrowBounds).not.toBeNull()
  expect(narrowBounds!.x).toBeGreaterThanOrEqual(0)
  expect(narrowBounds!.x + narrowBounds!.width).toBeLessThanOrEqual(390)
  await page.setViewportSize({ width: 1280, height: 720 })

  await page.locator('.graph-canvas').scrollIntoViewIfNeeded()
  const source = page.locator(`.react-flow__node[data-id="${secondId}"] .graph-default-output .react-flow__handle`)
  const target = page.locator(`.react-flow__node[data-id="${thirdId}"] .graph-input-handle`)
  const sourceBounds = await source.boundingBox()
  const targetBounds = await target.boundingBox()
  expect(sourceBounds).not.toBeNull()
  expect(targetBounds).not.toBeNull()
  await page.mouse.move(sourceBounds!.x + sourceBounds!.width / 2, sourceBounds!.y + sourceBounds!.height / 2)
  await page.mouse.down()
  await page.mouse.move(targetBounds!.x + targetBounds!.width / 2, targetBounds!.y + targetBounds!.height / 2, { steps: 12 })
  await page.mouse.up()
  await expect(alert).toHaveCount(0)
  await page.getByRole('button', { name: 'Опубликовать ↗' }).click()
  await expect(page.getByText('Форма опубликована', { exact: true })).toBeVisible()
})

test('protects edits on navigation and archives only after saving', async ({ page, api }) => {
  const form = await api.createDraft('Черновик для архива', [allQuestionTypes()[0]])
  await page.goto('/forms')
  await page.getByRole('link', { name: 'Черновик для архива', exact: true }).click()
  await page.getByPlaceholder('Название формы').fill('Изменённый черновик')
  await expect(page.getByText('Есть несохранённые изменения', { exact: true })).toBeVisible()
  await page.goBack()
  const dialog = page.getByRole('dialog', { name: 'Сохранить изменения?' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Остаться' }).click()
  await expect(page.getByPlaceholder('Название формы')).toHaveValue('Изменённый черновик')
  await expect((await api.get(form.id)).title).toBe('Черновик для архива')
  await page.getByRole('button', { name: 'Архивировать' }).click()
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Сохранить и архивировать' }).click()
  await expect(page.getByRole('button', { name: 'Восстановить' })).toBeVisible()
  const archived = await api.get(form.id)
  expect(archived.title).toBe('Изменённый черновик')
  expect(archived.status).toBe('archived')
  await page.getByRole('link', { name: '← Архив' }).click()
  await expect(page.getByRole('tab', { name: 'Архив' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('heading', { name: 'Изменённый черновик' })).toBeVisible()
  await page.getByRole('button', { name: 'Восстановить' }).click()
  await expect(page.getByRole('heading', { name: 'Архив пуст' })).toBeVisible()
  await page.getByRole('tab', { name: 'Активные' }).click()
  await expect(page.getByRole('heading', { name: 'Изменённый черновик' })).toBeVisible()
})

test('failed save keeps edits and allows discarding them explicitly', async ({ page, api }) => {
  const form = await api.createDraft('Сбой сохранения', [allQuestionTypes()[0]])
  await page.goto(`/forms/${form.id}/edit`)
  await page.getByPlaceholder('Название формы').fill('Правки остаются')
  await page.route(`**/api/v1/forms/${form.id}`, async route => {
    if (route.request().method() === 'PUT') {
      await route.fulfill({ status: 503, json: { error: { code: 'database_unavailable', message: 'Сервис временно недоступен' } } })
    } else await route.continue()
  })
  await page.getByRole('link', { name: '← Все формы' }).click()
  const dialog = page.getByRole('dialog', { name: 'Сохранить изменения?' })
  await dialog.getByRole('button', { name: 'Сохранить и выйти' }).click()
  await expect(dialog.getByRole('alert')).toContainText('Сервис временно недоступен')
  await expect(page.getByPlaceholder('Название формы')).toHaveValue('Правки остаются')
  await expect((await api.get(form.id)).title).toBe('Сбой сохранения')
  await dialog.getByRole('button', { name: 'Выйти без сохранения' }).click()
  await expect(page.getByRole('heading', { name: 'Мои формы' })).toBeVisible()
  await expect((await api.get(form.id)).title).toBe('Сбой сохранения')
})

test('downloads full CSV for the selected version and preserves older answers', async ({ page, api }) => {
  const text = 'Длинный; "ответ"\n' + 'я'.repeat(220)
  const first = await api.publish(await api.createDraft('Первая версия'))
  const oldSubmission = await api.submit(first, validAnswers(first, text), '=Формула')
  const oldVersion = (await api.versions(first.id)).items.find(version => version.version_number === 1)!
  const draft = await api.createVersion(first.id)
  const nextQuestion = { id: randomUUID(), type: 'text' as const, title: 'Новый вопрос', required: true, options: [], rating_min: null, rating_max: null }
  const latest = await api.publish(await api.save(draft, 'Вторая версия', [nextQuestion], { steps: [], layout: {} }))
  await api.submit(latest, validAnswers(latest, 'Новый ответ'))
  await page.goto(`/forms/${first.id}/results`)
  await expect(page.getByRole('combobox', { name: 'Версия результатов' })).toBeVisible()
  await expect(page.getByText('Новый вопрос')).toBeVisible()
  await page.getByRole('combobox', { name: 'Версия результатов' }).selectOption(oldVersion.id)
  await expect(page.getByText('Комментарий')).toBeVisible()
  await expect(page.getByText('Новый вопрос')).toHaveCount(0)
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Скачать CSV' }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toBe(`form-${first.id}-v1-results.csv`)
  const rows = parse(await buffer(await download.createReadStream()), { bom: true, delimiter: ';', columns: true }) as Record<string, string>[]
  expect(rows).toHaveLength(1)
  expect(rows[0]['ID ответа']).toBe(oldSubmission.id)
  expect(rows[0]['Имя респондента']).toBe("'=Формула")
  expect(rows[0]['1. Комментарий']).toBe(text)
  expect(rows[0]['4. Оценка']).toBe('0')
  expect(rows[0]['5. Необязательный ответ']).toBe('')
})

test('registration, logout and login preserve form access', async ({ page, api }) => {
  const form = await api.createDraft('Форма будущего аккаунта', [allQuestionTypes()[0]])
  const username = `test_${randomUUID().replaceAll('-', '').slice(0, 20)}`
  const password = 'TestPassword123!'
  await page.goto('/register')
  await page.getByRole('textbox', { name: 'Username' }).fill(username)
  await page.locator('input[autocomplete="new-password"]').first().fill(password)
  await page.locator('input[autocomplete="new-password"]').last().fill(password)
  await page.getByRole('button', { name: 'Зарегистрироваться', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Форма будущего аккаунта' })).toBeVisible()
  await expect((await api.me()).authenticated).toBe(true)
  await page.getByRole('button', { name: 'Выйти', exact: true }).click()
  await expect(page.getByRole('link', { name: 'Войти', exact: true }).first()).toBeVisible()
  await page.goto('/login')
  await page.getByRole('textbox', { name: 'Username' }).fill(username)
  await page.locator('input[autocomplete="current-password"]').fill(password)
  await page.getByRole('button', { name: 'Войти', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Форма будущего аккаунта' })).toBeVisible()
  expect((await api.me()).authenticated).toBe(true)
  expect((await api.get(form.id)).id).toBe(form.id)
  await page.getByRole('link', { name: 'Форма будущего аккаунта', exact: true }).click()
  await page.getByPlaceholder('Название формы').fill('Форма после входа')
  await page.getByRole('button', { name: 'Выйти', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Сохранить изменения?' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Остаться' }).click()
  expect((await api.me()).authenticated).toBe(true)
  await page.getByRole('button', { name: 'Выйти', exact: true }).click()
  await dialog.getByRole('button', { name: 'Сохранить и выйти' }).click()
  await expect(page.getByRole('link', { name: 'Войти', exact: true }).first()).toBeVisible()
  expect((await api.me()).authenticated).toBe(false)
  await page.goto('/login')
  await page.getByRole('textbox', { name: 'Username' }).fill(username)
  await page.locator('input[autocomplete="current-password"]').fill(password)
  await page.getByRole('button', { name: 'Войти', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Форма после входа' })).toBeVisible()
})

test('graph editor saves branching and public form follows the selected path', async ({ page, api }) => {
  const choiceId = randomUUID()
  const yesOption = randomUUID()
  const noOption = randomUUID()
  const yesId = randomUUID()
  const noId = randomUUID()
  const finalId = randomUUID()
  const questions: QuestionInput[] = [
    { id: choiceId, type: 'single_choice', title: 'Нужна помощь?', required: true, options: [{ id: yesOption, label: 'Да' }, { id: noOption, label: 'Нет' }], rating_min: null, rating_max: null },
    { id: yesId, type: 'text', title: 'Опишите задачу', required: true, options: [], rating_min: null, rating_max: null },
    { id: noId, type: 'text', title: 'Что понравилось?', required: true, options: [], rating_min: null, rating_max: null },
    { id: finalId, type: 'text', title: 'Общий комментарий', required: true, options: [], rating_min: null, rating_max: null },
  ]
  const form = await api.createDraft('Опрос с ветвлением', questions, { steps: [], layout: {} })
  await page.goto(`/forms/${form.id}/edit`)
  await page.getByRole('button', { name: 'Граф', exact: true }).click()
  await expect(page.locator('.react-flow__node')).toHaveCount(5)
  await page.locator('.graph-canvas').scrollIntoViewIfNeeded()
  async function connect(sourceSelector: string, targetId: string) {
    const sourceBounds = await page.locator(sourceSelector).boundingBox()
    const targetBounds = await page.locator(`.react-flow__node[data-id="${targetId}"] .graph-input-handle`).boundingBox()
    expect(sourceBounds).not.toBeNull()
    expect(targetBounds).not.toBeNull()
    await page.mouse.move(sourceBounds!.x + sourceBounds!.width / 2, sourceBounds!.y + sourceBounds!.height / 2)
    await page.mouse.down()
    await page.mouse.move(targetBounds!.x + targetBounds!.width / 2, targetBounds!.y + targetBounds!.height / 2, { steps: 12 })
    await page.mouse.up()
  }
  await connect(`.react-flow__node[data-id="${choiceId}"] .graph-choice-output:nth-child(1) .react-flow__handle`, yesId)
  await connect(`.react-flow__node[data-id="${choiceId}"] .graph-choice-output:nth-child(2) .react-flow__handle`, noId)
  await connect(`.react-flow__node[data-id="${yesId}"] .graph-default-output .react-flow__handle`, finalId)
  await connect(`.react-flow__node[data-id="${noId}"] .graph-default-output .react-flow__handle`, finalId)
  await page.locator(`.react-flow__node[data-id="${noId}"]`).click()
  await expect(page.getByRole('combobox', { name: 'Выбрать вопрос' })).toHaveValue(noId)
  const graphNode = page.locator(`.react-flow__node[data-id="${noId}"]`)
  const bounds = await graphNode.boundingBox()
  expect(bounds).not.toBeNull()
  await page.mouse.move(bounds!.x + bounds!.width / 2, bounds!.y + bounds!.height / 2)
  await page.mouse.down()
  await page.mouse.move(bounds!.x + bounds!.width / 2 + 70, bounds!.y + bounds!.height / 2 + 20, { steps: 6 })
  await page.mouse.up()
  await page.getByRole('checkbox', { name: 'Один ответ с браузера' }).check()
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(page.getByText('Сохранено', { exact: true })).toBeVisible()
  await expect.poll(async () => (await api.get(form.id)).flow.steps.length).toBe(3)
  await page.getByRole('button', { name: 'Опубликовать ↗' }).click()
  await expect(page.getByText('Форма опубликована', { exact: true })).toBeVisible()
  const published = await api.get(form.id)
  expect(published.flow.steps[0].rules.map(rule => rule.option_id)).toEqual([yesOption, noOption])
  expect(published.flow.steps.find(step => step.source === yesId)?.default_target).toBe(finalId)
  expect(published.flow.steps.find(step => step.source === noId)?.default_target).toBe(finalId)
  expect(published.flow.layout[noId]).toBeDefined()

  await page.goto(`/f/${published.slug}`)
  await page.getByRole('radiogroup', { name: 'Нужна помощь?' }).getByRole('radio', { name: 'Да' }).check()
  await expect(page.getByRole('region', { name: 'Опишите задачу' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Что понравилось?' })).toHaveCount(0)
  await page.getByRole('textbox', { name: 'Опишите задачу' }).fill('Помогите с настройкой')
  await page.getByRole('textbox', { name: 'Общий комментарий' }).fill('Спасибо')
  await page.getByRole('radiogroup', { name: 'Нужна помощь?' }).getByRole('radio', { name: 'Нет' }).check()
  await expect(page.getByRole('region', { name: 'Опишите задачу' })).toHaveCount(0)
  await page.getByRole('radiogroup', { name: 'Нужна помощь?' }).getByRole('radio', { name: 'Да' }).check()
  await expect(page.getByRole('textbox', { name: 'Опишите задачу' })).toHaveValue('')
  await page.getByRole('textbox', { name: 'Опишите задачу' }).fill('Помогите с настройкой')
  await page.getByRole('button', { name: 'Отправить ответы' }).click()
  await expect(page.getByRole('heading', { name: 'Спасибо за ответ' })).toBeVisible()

  await page.goto(`/f/${published.slug}`)
  await expect(page.getByRole('heading', { name: 'Вы уже ответили' })).toBeVisible()
  await page.context().clearCookies({ name: 'form_respondent' })
  await page.reload()
  await page.getByRole('radiogroup', { name: 'Нужна помощь?' }).getByRole('radio', { name: 'Нет' }).check()
  await expect(page.getByRole('region', { name: 'Опишите задачу' })).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Что понравилось?' })).toBeVisible()
  await page.getByRole('textbox', { name: 'Что понравилось?' }).fill('Скорость')
  await page.getByRole('textbox', { name: 'Общий комментарий' }).fill('Отлично')
  await page.getByRole('button', { name: 'Отправить ответы' }).click()
  await expect(page.getByRole('heading', { name: 'Спасибо за ответ' })).toBeVisible()
  const submissions = await api.submissions(form.id)
  expect(submissions.total).toBe(2)
})

test('graph editor connects labeled choice outputs to one target', async ({ page, api }) => {
  const choiceId = randomUUID()
  const firstOption = randomUUID()
  const secondOption = randomUUID()
  const middleId = randomUUID()
  const targetId = randomUUID()
  const form = await api.createDraft('Граф с точками связи', [
    { id: choiceId, type: 'single_choice', title: 'Выберите направление', required: true, options: [{ id: firstOption, label: 'Продажи' }, { id: secondOption, label: 'Поддержка' }], rating_min: null, rating_max: null },
    { id: middleId, type: 'text', title: 'Промежуточный вопрос', required: false, options: [], rating_min: null, rating_max: null },
    { id: targetId, type: 'text', title: 'Общий следующий шаг', required: false, options: [], rating_min: null, rating_max: null },
  ], { steps: [], layout: {} })

  await page.goto(`/forms/${form.id}/edit`)
  await page.getByRole('button', { name: 'Граф', exact: true }).click()
  const choiceNode = page.locator(`.react-flow__node[data-id="${choiceId}"]`)
  await expect(choiceNode.locator('.graph-choice-output')).toHaveCount(2)
  await expect(choiceNode.locator('.graph-choice-output').nth(0)).toContainText('Продажи')
  await expect(choiceNode.locator('.graph-choice-output').nth(1)).toContainText('Поддержка')

  await page.locator('.graph-canvas').scrollIntoViewIfNeeded()
  const targetHandle = page.locator(`.react-flow__node[data-id="${targetId}"] .graph-input-handle`)
  async function connectOutput(index: number) {
    const sourceBounds = await choiceNode.locator('.graph-choice-output').nth(index).locator('.react-flow__handle').boundingBox()
    const targetBounds = await targetHandle.boundingBox()
    expect(sourceBounds).not.toBeNull()
    expect(targetBounds).not.toBeNull()
    await page.mouse.move(sourceBounds!.x + sourceBounds!.width / 2, sourceBounds!.y + sourceBounds!.height / 2)
    await page.mouse.down()
    await page.mouse.move(targetBounds!.x + targetBounds!.width / 2, targetBounds!.y + targetBounds!.height / 2, { steps: 12 })
    await page.mouse.up()
  }

  await connectOutput(0)
  await connectOutput(1)
  await expect(page.getByRole('button', { name: 'Отсоединить связь default' })).toBeVisible()
  await page.getByRole('button', { name: 'Отсоединить связь default' }).click()
  await expect(page.getByRole('button', { name: 'Отсоединить связь default' })).toHaveCount(0)
  await connectOutput(0)
  await connectOutput(1)
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(page.getByText('Сохранено', { exact: true })).toBeVisible()
  const saved = await api.get(form.id)
  const step = saved.flow.steps.find(item => item.source === choiceId)
  expect(step?.default_target).toBe(targetId)
  expect(step?.rules).toHaveLength(0)
})

test('reports browser errors without sending the message or public slug', async ({ page }) => {
  await page.goto('/f/private-form-slug')
  const reportPromise = page.waitForRequest(request => request.url().endsWith('/api/v1/telemetry/client-errors'))
  await page.evaluate(() => {
    window.dispatchEvent(new ErrorEvent('error', { error: new TypeError('private respondent answer') }))
  })
  const report = await reportPromise
  expect(report.postDataJSON()).toEqual({
    kind: 'runtime_error',
    area: 'public',
    name: 'TypeError',
  })
  expect(report.postData()).not.toContain('private')
  const response = await report.response()
  expect(response?.status()).toBe(204)
})
