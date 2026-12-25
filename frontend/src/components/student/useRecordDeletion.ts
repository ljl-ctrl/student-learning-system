import { ref } from 'vue'
import { ApiError } from '@/api/client'
import { useAppDataStore } from '@/stores/appData'
import { useToastStore } from '@/stores/toast'

export function useRecordDeletion(studentId: () => string) {
  const deleting = ref('')
  const toast = useToastStore()
  const cache = useAppDataStore()

  async function remove(key: string, label: string, request: (id: string) => Promise<void>) {
    const student = studentId()
    if (!student || !key || deleting.value || !window.confirm(`确定删除${label}？删除后无法恢复。`)) return false
    deleting.value = key
    try {
      await request(student)
      cache.invalidateStudent(student)
      if (student !== studentId()) return false
      toast.success(`已删除${label}`)
      return true
    } catch (err) {
      if (err instanceof ApiError && ([404, 405, 501].includes(err.status) || err.code === 'DELETE_UNCONFIRMED')) {
        toast.warning('删除接口尚未就绪或结果待确认，请刷新后核对。')
      } else if (err instanceof ApiError && err.status === 403) {
        toast.warning('当前账号无权删除这条记录。')
      } else {
        toast.danger(err instanceof ApiError ? err.message : '未能确认删除结果，请刷新后核对。')
      }
      return false
    } finally {
      deleting.value = ''
    }
  }
  return { deleting, remove }
}
