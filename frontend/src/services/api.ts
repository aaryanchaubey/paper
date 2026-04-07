import axios from 'axios';

const api = axios.create({
    baseURL: '/api',
    headers: { 'Content-Type': 'application/json' },
    timeout: 10000,
});

// Attach JWT token from localStorage
api.interceptors.request.use((config) => {
    const token = localStorage.getItem('ag_token');
    if (token) config.headers.Authorization = `Bearer ${token}`;
    return config;
});

// Handle 401
api.interceptors.response.use(
    (res) => res,
    (err) => {
        if (err.response?.status === 401) {
            localStorage.removeItem('ag_token');
            window.location.href = '/login';
        }
        return Promise.reject(err);
    }
);

export default api;
