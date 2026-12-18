from rest_framework.permissions import BasePermission


class IsAgent(BasePermission):
    """Agents and admins: the sales/operations floor."""

    message = "Agent access required."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_agent)


class IsAdminRole(BasePermission):
    message = "Admin access required."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_admin_role)
