import http from './http'

export const createOrder = (data) => http.post('/orders', data)
export const getMyOrders = () => http.get('/orders/my')
export const getOrder = (id) => http.get(`/orders/${id}`)
export const payOrder = (id) => http.post(`/orders/${id}/pay`)
export const cancelOrder = (id) => http.post(`/orders/${id}/cancel`)
