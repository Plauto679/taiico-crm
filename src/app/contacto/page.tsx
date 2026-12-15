import ContactHistory from '@/components/contacto/ContactHistory';

export default async function ContactPage({ searchParams }: {
  searchParams: Promise<{client_id?: string; policy?: string; event?: string}>
}) {
  const { client_id, policy, event } = await searchParams;
  return <ContactHistory key={JSON.stringify([client_id, policy, event])} clientId={client_id} policy={policy} event={event} />;
}
