import { apiFetch } from './api'
import type {
  AcademicProfileOut,
  AcademicProfileUpdatePayload,
  AcademicYearCreatePayload,
  AcademicYearOut,
  SemesterCreatePayload,
  SemesterOut,
} from '../types/settings'

export const settingsService = {
  getProfile(token: string | null): Promise<AcademicProfileOut> {
    return apiFetch<AcademicProfileOut>('/profile', token)
  },

  updateProfile(
    data: AcademicProfileUpdatePayload,
    token: string | null,
  ): Promise<AcademicProfileOut> {
    return apiFetch<AcademicProfileOut>('/profile', token, {
      method: 'PUT',
      body: JSON.stringify(data),
    })
  },

  listAcademicYears(token: string | null): Promise<AcademicYearOut[]> {
    return apiFetch<AcademicYearOut[]>('/academic-years', token)
  },

  createAcademicYear(
    data: AcademicYearCreatePayload,
    token: string | null,
  ): Promise<AcademicYearOut> {
    return apiFetch<AcademicYearOut>('/academic-years', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  deleteAcademicYear(
    id: string,
    token: string | null,
  ): Promise<{ deleted: boolean; id: string }> {
    return apiFetch<{ deleted: boolean; id: string }>(`/academic-years/${id}`, token, {
      method: 'DELETE',
    })
  },

  listSemesters(token: string | null): Promise<SemesterOut[]> {
    return apiFetch<SemesterOut[]>('/semesters', token)
  },

  createSemester(
    data: SemesterCreatePayload,
    token: string | null,
  ): Promise<SemesterOut> {
    return apiFetch<SemesterOut>('/semesters', token, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },

  deleteSemester(
    id: string,
    token: string | null,
  ): Promise<{ deleted: boolean; id: string }> {
    return apiFetch<{ deleted: boolean; id: string }>(`/semesters/${id}`, token, {
      method: 'DELETE',
    })
  },
}
