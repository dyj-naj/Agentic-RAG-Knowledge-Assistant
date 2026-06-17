import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import ProtectedRoute from './components/ProtectedRoute'
import AdminRoute from './components/AdminRoute'
import Login from './pages/Login'
import Register from './pages/Register'
import Conversation from './pages/Conversation'
import Knowledge from './pages/Knowledge'
import AdminLayout from './pages/admin/AdminLayout'
import Dashboard from './pages/admin/Dashboard'
import UserManager from './pages/admin/UserManager'
import ConversationManager from './pages/admin/ConversationManager'
import KnowledgeManager from './pages/admin/KnowledgeManager'
import GlobalKnowledgeManager from './pages/admin/GlobalKnowledgeManager'
import EvaluationManager from './pages/admin/EvaluationManager'
import SystemSettings from './pages/admin/SystemSettings'

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route
            path="/chat"
            element={
              <ProtectedRoute>
                <Conversation />
              </ProtectedRoute>
            }
          />
          <Route
            path="/chat/:conversationId"
            element={
              <ProtectedRoute>
                <Conversation />
              </ProtectedRoute>
            }
          />
          <Route
            path="/knowledge"
            element={
              <ProtectedRoute>
                <Knowledge />
              </ProtectedRoute>
            }
          />
          {/* Admin Routes */}
          <Route
            path="/admin"
            element={
              <AdminRoute>
                <AdminLayout />
              </AdminRoute>
            }
          >
            <Route index element={<Dashboard />} />
            <Route path="users" element={<UserManager />} />
            <Route path="conversations" element={<ConversationManager />} />
            <Route path="knowledge" element={<KnowledgeManager />} />
            <Route path="global-knowledge" element={<GlobalKnowledgeManager />} />
            <Route path="evaluation" element={<EvaluationManager />} />
            <Route path="settings" element={<SystemSettings />} />
          </Route>
          <Route path="*" element={<Navigate to="/chat" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}
