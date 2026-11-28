import { createRouter, createWebHistory } from 'vue-router'

import LoanTransferView from '@/views/LoanTransferView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/loan-transfer', name: 'loan-transfer', component: LoanTransferView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
