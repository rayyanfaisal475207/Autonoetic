import { describe, expect, it } from 'vitest';
import { matchStarterList, STARTER_CATEGORIES, type StarterCategory } from './starter-list';

const ALL = [...STARTER_CATEGORIES];
const page = (host: string, path = '/') => ({ host, path });

describe('starter private list', () => {
  it.each<[string, string, StarterCategory | null]>([
    ['bank.test', '/', 'banking_payments'],
    ['www.mybank.com', '/accounts', 'banking_payments'],
    ['www.paypal.com', '/myaccount', 'banking_payments'],
    ['online.hbl.com', '/', null],
    ['jazzcash.com.pk', '/', 'banking_payments'],
    ['www.webmd.com', '/a', 'health'],
    ['cityhospital.org', '/', 'health'],
    ['portal.nhs.uk', '/', 'health'],
    ['www.irs.gov', '/', 'government_id'],
    ['nadra.gov.pk', '/', 'government_id'],
    ['www.gov.uk', '/', 'government_id'],
    ['mail.test', '/', 'webmail'],
    ['mail.google.com', '/mail/u/0/', 'webmail'],
    ['outlook.live.com', '/mail/', 'webmail'],
    ['webmail.example.org', '/', 'webmail'],
    ['site.test', '/login.html', 'sign_in'],
    ['example.com', '/signin', 'sign_in'],
    ['example.com', '/account/login/', 'sign_in'],
    ['example.com', '/oauth/authorize', 'sign_in'],
    ['accounts.google.com', '/', 'sign_in'],
    ['login.microsoftonline.com', '/common', 'sign_in'],
    ['example.com', '/logins-history', null],
    ['example.com', '/blog/how-to-login-faster', null],
    ['localhost', '/', 'local_network'],
    ['api.localhost', '/', 'local_network'],
    ['127.0.0.1', '/', 'local_network'],
    ['10.0.0.8', '/admin', 'local_network'],
    ['172.20.1.1', '/', 'local_network'],
    ['192.168.1.1', '/', 'local_network'],
    ['[::1]', '/', 'local_network'],
    ['printer.local', '/', 'local_network'],
    ['172.32.0.1', '/', null],
    ['arxiv.org', '/abs/2501.00001', null],
    ['github.com', '/rayyan/autonoetic', null],
    ['docs.python.org', '/3/library/asyncio.html', null],
    ['en.wikipedia.org', '/wiki/Bank', null],
  ])('%s%s -> %s', (host, path, expected) => {
    expect(matchStarterList(page(host, path), ALL)).toBe(expected);
  });

  it('ignores categories the user turned off', () => {
    expect(matchStarterList(page('bank.test'), ALL.filter((c) => c !== 'banking_payments'))).toBeNull();
    expect(matchStarterList(page('localhost'), [])).toBeNull();
  });

  it('is case-insensitive on the host', () => {
    expect(matchStarterList(page('MAIL.Example.com'), ALL)).toBe('webmail');
  });
});
