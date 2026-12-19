<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getDrinks } from '@/api/drink'
import { createOrder, payOrder } from '@/api/order'

const CATEGORY_LABEL = { MILK_TEA: '奶茶', FRUIT_TEA: '果茶', COFFEE: '咖啡' }
const categories = [
  { label: '全部', value: '' },
  { label: '奶茶', value: 'MILK_TEA' },
  { label: '果茶', value: 'FRUIT_TEA' },
  { label: '咖啡', value: 'COFFEE' },
]

const drinks = ref([])
const loading = ref(false)
const keyword = ref('')
const category = ref('')
const quantities = ref({})
const orderingId = ref(null)

const formatYuan = (cents) => `¥${(Number(cents || 0) / 100).toFixed(2)}`

async function loadDrinks() {
  loading.value = true
  try {
    drinks.value = await getDrinks({
      keyword: keyword.value.trim() || undefined,
      category: category.value || undefined,
    })
    for (const d of drinks.value) {
      if (quantities.value[d.id] === undefined) {
        quantities.value[d.id] = d.stock > 0 ? 1 : 0
      }
    }
  } catch (e) {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}

async function handleOrder(drink) {
  if (orderingId.value) return
  const quantity = quantities.value[drink.id] || 1

  orderingId.value = drink.id
  try {
    const order = await createOrder({ drinkId: drink.id, quantity })
    ElMessage.success(`下单成功！订单号 ${order.orderNo}，应付 ${formatYuan(order.totalCents)}`)

    const goPay = await ElMessageBox.confirm('订单已创建，是否立即模拟支付？', '下单成功', {
      confirmButtonText: '去支付',
      cancelButtonText: '稍后支付',
      type: 'success',
    }).then(() => true).catch(() => false)

    if (goPay) {
      await payOrder(order.id)
      ElMessage.success('支付成功！发券、积分和小票会异步到账～')
    }
    await loadDrinks()
  } catch (e) {
    loadDrinks()
  } finally {
    orderingId.value = null
  }
}

onMounted(loadDrinks)
</script>

<template>
  <div class="drink-page">
    <div class="toolbar">
      <el-input
        v-model="keyword"
        placeholder="搜索饮品名称，回车搜索"
        clearable
        style="width: 240px"
        @keyup.enter="loadDrinks"
        @clear="loadDrinks"
      />
      <el-radio-group v-model="category" @change="loadDrinks">
        <el-radio-button v-for="c in categories" :key="c.value" :value="c.value">
          {{ c.label }}
        </el-radio-button>
      </el-radio-group>
      <el-button type="primary" @click="loadDrinks">搜索</el-button>
    </div>

    <div v-loading="loading" class="drink-grid">
      <el-empty v-if="!loading && drinks.length === 0" description="没有找到符合条件的饮品" />

      <el-card v-for="d in drinks" :key="d.id" class="drink-card" shadow="hover">
        <div class="drink-name">{{ d.name }}</div>
        <el-tag size="small" effect="plain">{{ CATEGORY_LABEL[d.category] || d.category }}</el-tag>
        <div class="price">{{ formatYuan(d.priceCents) }}</div>
        <div class="stock" :class="{ danger: d.stock <= 0 }">
          {{ d.stock > 0 ? `库存 ${d.stock} 杯` : '已售罄' }}
        </div>
        <div class="actions">
          <el-input-number
            v-model="quantities[d.id]"
            :min="1"
            :max="Math.min(10, Math.max(1, d.stock))"
            :disabled="d.stock <= 0"
            size="small"
          />
          <el-button
            type="primary"
            :disabled="d.stock <= 0"
            :loading="orderingId === d.id"
            @click="handleOrder(d)"
          >
            立即下单
          </el-button>
        </div>
      </el-card>
    </div>
  </div>
</template>

<style scoped>
.toolbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 20px; }
.drink-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 16px;
  min-height: 120px;
}
.drink-card { border-radius: 14px; }
.drink-name { font-size: 17px; font-weight: 600; margin-bottom: 8px; }
.price { color: #e4393c; font-size: 22px; font-weight: 700; margin: 12px 0 4px; }
.stock { font-size: 13px; color: #888; margin-bottom: 12px; }
.stock.danger { color: #c45656; }
.actions { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
</style>
