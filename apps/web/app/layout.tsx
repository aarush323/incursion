import '@fontsource-variable/geist'
import '@fontsource-variable/noto-sans-devanagari'
import '@fontsource/instrument-serif/400.css'
import '@fontsource/instrument-serif/400-italic.css'
import './base.css'
import './workspace.css'
export const metadata = {title:'Fieldmark · Skill passport',description:'Share evidence of what you’ve built.',robots:{index:false,follow:false}}
export default function Layout({children}:{children:React.ReactNode}){
  return <html lang="en"><body>{children}</body></html>
}
