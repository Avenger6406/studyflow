import { Link } from 'react-router';
import { useMe } from '../api/hooks';
import { Logo } from '../components/ui';

export function NotFoundPage() {
  const me = useMe();
  return (
    <main className="auth" id="main">
      <div className="empty">
        <Logo size={36} />
        <h1 style={{ marginTop: 16 }}>This page doesn’t exist</h1>
        <p>The link may be old, or the address has a typo.</p>
        <Link className="btn" to={me.data ? '/today' : '/'}>
          {me.data ? 'Go to today’s plan' : 'Go to the home page'}
        </Link>
      </div>
    </main>
  );
}
