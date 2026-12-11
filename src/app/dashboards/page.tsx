import { ControlDashboard, DashboardConfig } from '@/components/dashboards/ControlDashboard';
import { fetchFromApi } from '@/lib/api';
export const dynamic='force-dynamic';
export default async function DashboardsPage(){
 const config=await fetchFromApi<DashboardConfig>('/dashboards');
 return <ControlDashboard initial={config}/>;
}
