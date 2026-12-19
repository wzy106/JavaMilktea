<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getMyOrders, payOrder, cancelOrder } from '@/api/order'

const STATUS_META = {
  UNPAID: { text: '待支付', type: 'warning' },
  PAID: { text: '已支付', type: 'success' },
  MAKING: { text: '制作中', type: 'primary' },
  DONE: { text: '已完成', type: 'info' },
  CANCELLED: { text: '已取消', type: 'info' },
}

const orders = ref([])
const loading = ref(false)
const actingId = ref(null)

const formatYuan = (cents) => `¥${(Number(cents || 0) / 100).toFixed(2)}`

async function loadOrders() {
  loading.value = true
  try {
    orders.value = (await getMyOrders()) || []
  } catch (e) {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}

async function handlePay(order) {
  if (actingId.value) return
  actingId.value = order.id
  try {
    await payOrder(order.id)
    ElMessage.success('支付成功！优惠券和积分将通过消息队列异步到账～')
    await loadOrders()
  } catch (e) {
    await loadOrders()
  } finally {
    actingId.value = null
  }
}

async function handleCancel(order) {
  if (actingId.value) return
  const ok = await ElMessageBox.confirm(
    `确定取消订单 ${order.orderNo} 吗？取消后会回补库存。`,
    '取消订单',
    { confirmButtonText: '确定取消', cancelButtonText: '再想想', type: 'warning' }
  ).then(() => true).catch(() => false)
  if (!ok) return

  actingId.value = order.id
  try {
    await cancelOrder(order.id)
    ElMessage.success('订单已取消，库存已回补')
    await loadOrders()
  } catch (e) {
    await loadOrders()
  } finally {
    actingId.value = null
  }
}

onMounted(loadOrders)
</script>

<template>
  <div class="order-page">
    <div class="page-head">
      <h2>我的订单</h2>
      <el-button :loading="loading" @click="loadOrders">刷新</el-button>
    </div>

    <div v-loading="loading" class="order-list">
      <el-empty v-if="!loading && orders.length === 0" description="还没有订单，去点一杯吧～" />

      <el-card v-for="o in orders" :key="o.id" class="order-card" shadow="never">
        <div class="order-head">
          <span class="order-no">订单号：{{ o.orderNo }}</span>
          <el-tag :type="STATUS_META[o.status]?.type || 'info'">
            {{ STATUS_META[o.status]?.text || o.status }}
          </el-tag>
        </div>

        <div class="order-body">
          <span>订单 ID：{{ o.id }}</span>
          <span>下单时间：{{ o.createdAt || '-' }}</span>
          <span class="total">金额：{{ formatYuan(o.totalCents) }}</span>
        </div>

        <div v-if="o.status === 'UNPAID'" class="order-actions">
          <el-button type="primary" size="small" :loading="actingId === o.id" @click="handlePay(o)">
            模拟支付
          </el-button>
          <el-button size="small" :disabled="actingId === o.id" @click="handleCancel(o)">取消订单</el-button>
        </div>
      </el-card>
    </div>
  </div>
</template>

<style scoped>
.page-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.order-list { min-height: 120px; display: flex; flex-direction: column; gap: 14px; }
.order-card { border-radius: 12px; }
.order-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.order-no { font-weight: 600; }
.order-body { display: flex; flex-wrap: wrap; gap: 20px; color: #666; font-size: 14px; }
.order-body .total { color: #e4393c; font-weight: 700; }
.order-actions { margin-top: 14px; display: flex; gap: 8px; }
</style>
