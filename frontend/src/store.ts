import { reactive } from 'vue'
import type { DiagnosisResult } from './api/bridge-api'

export const store = reactive<{ diagnosis: DiagnosisResult | null }>({
  diagnosis: null,
})
