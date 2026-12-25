import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior(to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    if (to.hash && to.name !== 'student-detail') return { el: to.hash, behavior: 'smooth' }
    return { top: 0 }
  },
  routes: [
    {
      path: '/',
      redirect: '/workbench',
    },
    {
      path: '/workbench',
      name: 'workbench',
      component: () => import('@/views/WorkbenchView.vue'),
      meta: { title: '待办工作台' },
    },
    {
      path: '/students',
      name: 'students',
      component: () => import('@/views/StudentsListView.vue'),
      meta: { title: '学生档案' },
    },
    {
      path: '/students/new',
      name: 'student-new',
      component: () => import('@/views/StudentNewView.vue'),
      meta: { title: '入学建档' },
    },
    {
      path: '/students/:id',
      name: 'student-detail',
      component: () => import('@/views/StudentDetailView.vue'),
      meta: { title: '学生详情' },
    },
    {
      path: '/students/:id/coverage',
      redirect: ({ params, query }) => ({
        name: 'student-detail',
        params: { id: params.id },
        query,
        hash: '#exams',
      }),
    },
    {
      path: '/students/:id/assessments',
      name: 'student-assessments',
      component: () => import('@/views/StudentAssessmentsView.vue'),
      meta: { title: '入学测评与诊断' },
    },
    {
      path: '/students/:id/consultation',
      name: 'student-consultation',
      redirect: ({ params, query }) => ({
        name: 'student-detail',
        params: { id: params.id },
        query,
        hash: '#enrollment',
      }),
    },
    {
      path: '/students/:id/plan',
      name: 'student-plan',
      component: () => import('@/views/StudentPlanView.vue'),
      meta: { title: '个性化教学计划' },
    },
    {
      path: '/exams',
      name: 'exams',
      redirect: { name: 'students', query: { todo: 'missing' }, hash: '' },
    },
    {
      path: '/students/:id/exams/:examId',
      name: 'student-exam-review',
      component: () => import('@/views/StudentExamReviewView.vue'),
      meta: { title: '试卷复盘与证据链' },
    },
    {
      path: '/students/:id/meetings',
      name: 'student-meetings',
      component: () => import('@/views/StudentMeetingsView.vue'),
      meta: { title: '家长会报告与会后记录' },
    },
    {
      path: '/renewals',
      name: 'renewals',
      redirect: ({ query }) => {
        if (typeof query.student === 'string' && query.student) {
          return {
            name: 'student-detail',
            params: { id: query.student },
            query: { from_todo: 'renewal' },
            hash: '#renewal',
          }
        }
        return { name: 'students', query: { todo: 'renewal' }, hash: '' }
      },
    },
    {
      path: '/management',
      name: 'management',
      component: () => import('@/views/ManagementView.vue'),
      meta: { title: '运营总览与主动风控' },
    },
    {
      path: '/integrations',
      name: 'integrations',
      component: () => import('@/views/IntegrationsView.vue'),
      meta: { title: '外部集成状态' },
    },
    {
      path: '/coach',
      name: 'coach',
      component: () => import('@/views/CoachView.vue'),
      meta: { title: 'AI 谈单教练' },
    },
    {
      path: '/lessons/:lessonId/feedback/:studentId',
      name: 'lesson-feedback',
      component: () => import('@/views/LessonFeedbackView.vue'),
      meta: { title: '课堂反馈' },
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/workbench',
    },
  ],
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : '工作台'
  document.title = `${title} · 学情系统`
})

export default router
