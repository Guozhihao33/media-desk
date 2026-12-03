'use strict';
document.getElementById('login-form').addEventListener('submit',async event=>{
 event.preventDefault();const form=event.currentTarget,button=form.querySelector('button'),error=document.getElementById('login-error');
 button.disabled=true;button.textContent='正在登录…';error.textContent='';
 try{const response=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:form.password.value})});const result=await response.json();if(!response.ok)throw Error(result.error||'登录未完成，请稍后重试。');location.replace('/');}
 catch(err){error.textContent=err.message;form.password.focus();}
 finally{button.disabled=false;button.textContent='登录工作台';}
});
