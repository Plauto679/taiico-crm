'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { MessagesSquare } from 'lucide-react';
import { fetchFromApi } from '@/lib/api';

export function HistoryLink({clientId='', policy=''}: {clientId?: string; policy?: string}) {
  const [verified,setVerified] = useState('');
  const scope = new URLSearchParams({client_id:clientId,policy}).toString();
  useEffect(()=>{
    if(!clientId && !policy) return;
    const controller = new AbortController();
    fetchFromApi<{total:number}>('/communications/policies?'+scope,{signal:controller.signal})
      .then(data=>{if(data.total && !controller.signal.aborted)setVerified(scope);})
      .catch(()=>{ /* Outside the pilot, keep the original screen unchanged. */ });
    return ()=>controller.abort();
  },[scope,clientId,policy]);
  return verified===scope ? <Link href={'/contacto?'+scope} className="my-2 inline-flex items-center gap-2 text-sm font-semibold text-blue-700 hover:underline">
    <MessagesSquare size={16}/>Historial de contacto</Link> : null;
}
