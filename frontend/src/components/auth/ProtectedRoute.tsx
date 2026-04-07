import { Navigate } from 'react-router-dom';

export default function ProtectedRoute({ children }: { children: React.ReactNode }) {
    const token = localStorage.getItem('ag_token');
    const isDev = import.meta.env.DEV;

    // In development, allow access without token for convenience
    if (!token && !isDev) {
        return <Navigate to="/login" replace />;
    }

    return <>{children}</>;
}
