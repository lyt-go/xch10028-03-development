import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import DatingCompareView from '@/views/DatingCompareView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 年代比对视图为固定业务入口，必须排在 /:moduleKey 通配路由之前。
    { path: '/dating-comparison', name: 'dating-comparison', component: DatingCompareView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
