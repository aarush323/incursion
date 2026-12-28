import '@fontsource-variable/geist'
import '@fontsource-variable/noto-sans-devanagari'
import '@fontsource/instrument-serif/400.css'
import '@fontsource/instrument-serif/400-italic.css'
import './base.css'
import './workspace.css'
import './ui.css'
export const metadata = {title:'Fieldmark · Verified Proof of Work',description:'Build a tamper-evident work record from real engineering work and share blind skill proof with employers.',robots:{index:false,follow:false}}
export default function Layout({children}:{children:React.ReactNode}){
  return <html lang="en"><body>{children}</body></html>
}
