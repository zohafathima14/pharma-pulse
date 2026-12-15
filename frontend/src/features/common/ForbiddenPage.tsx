import { AccessDenied, PageContainer } from '../../components/ui';

export function ForbiddenPage() {
  return (
    <PageContainer
      title="Access Denied"
      subtitle="Insufficient permissions for the requested pharmacy operation."
      breadcrumbs={[
        { label: 'Dashboard', to: '/dashboard', icon: 'dashboard' },
        { label: '403 Restricted' },
      ]}
    >
      <AccessDenied />
    </PageContainer>
  );
}
