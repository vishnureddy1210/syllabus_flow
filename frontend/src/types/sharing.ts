export interface ShareLinkOut {
  share_token: string
  share_path: string
}

export interface SharedTopicOut {
  id: string
  title: string
  item_type: string
  hierarchy_level: number
  display_order: number
  estimated_minutes: number | null
  children: SharedTopicOut[]
}

export interface SharedChapterOut {
  id: string
  chapter_number: number
  title: string
  description: string | null
  topics: SharedTopicOut[]
}

export interface SharedUnitOut {
  id: string
  unit_number: number
  title: string
  description: string | null
  chapters: SharedChapterOut[]
  topics: SharedTopicOut[]
}

export interface SharedSyllabusOut {
  name: string
  code: string | null
  credits: string | number | null
  units: SharedUnitOut[]
}

export interface CloneSyllabusOut {
  subject_id: string
  name: string
}
