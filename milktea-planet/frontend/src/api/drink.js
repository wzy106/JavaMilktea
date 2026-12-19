import http from './http'

export const getDrinks = (params) => http.get('/drinks', { params })
export const getDrink = (id) => http.get(`/drinks/${id}`)
