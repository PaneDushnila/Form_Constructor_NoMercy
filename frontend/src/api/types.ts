export type QuestionType = 'text' | 'single_choice' | 'multiple_choice' | 'rating'
export type FormStatus = 'draft' | 'published'

export type Option = {
  id: string
  label: string
}

export type Question = {
  id: string
  type: QuestionType
  title: string
  required: boolean
  position: number
  options: Option[]
  rating_min: number | null
  rating_max: number | null
}

export type QuestionInput = Omit<Question, 'position'>

export type Form = {
  id: string
  title: string
  description: string
  status: FormStatus
  revision: number
  slug: string | null
  public_path: string | null
  created_at: string
  updated_at: string
  published_at: string | null
  questions: Question[]
}

export type FormListItem = {
  id: string
  title: string
  status: FormStatus
  revision: number
  created_at: string
  updated_at: string
  published_at: string | null
  public_path: string | null
}

export type FormListResponse = {
  items: FormListItem[]
  total: number
  limit: number
  offset: number
}

export type FormUpdateRequest = {
  revision: number
  title: string
  description: string
  questions: QuestionInput[]
}

export type PublicForm = Pick<Form, 'id' | 'title' | 'description' | 'questions'>

export type AnswerInput =
  | { question_id: string; text_value: string }
  | { question_id: string; option_ids: string[] }
  | { question_id: string; rating_value: number }

export type SummaryOption = {
  option_id: string
  label: string
  count: number
}

export type RatingDistributionItem = {
  value: number
  count: number
}

export type SummaryQuestion = {
  question_id: string
  type: QuestionType
  title: string
  answered_count: number
  skipped_count: number
  options: SummaryOption[] | null
  average: number | null
  distribution: RatingDistributionItem[] | null
}

export type Summary = {
  total_submissions: number
  questions: SummaryQuestion[]
}

export type Submission = {
  id: string
  submitted_at: string
}

export type SubmissionListResponse = {
  items: Submission[]
  total: number
  limit: number
  offset: number
}

export type SubmissionDetailAnswer = {
  question_id: string
  question_title: string
  question_type: QuestionType
  text_value: string | null
  rating_value: number | null
  options: Option[]
}

export type SubmissionDetail = {
  id: string
  submitted_at: string
  answers: SubmissionDetailAnswer[]
}

export type PublishResponse = {
  id: string
  status: 'published'
  revision: number
  slug: string
  public_path: string
  published_at: string
}

export type ApiErrorDetail = {
  path?: string
  code: string
}
