// Lista los jobs de Jenkins con los usuarios y grupos que tienen Item/Read por proyecto y el último build.
// Uso: python3 jenkins-admin.py script jenkins-jobs-auth.groovy
import hudson.security.AuthorizationMatrixProperty
Jenkins.instance.getAllItems(hudson.model.Job).sort { it.fullName }.each { j ->
  def p = j.getProperty(AuthorizationMatrixProperty)
  def readers = p ? p.getGrantedPermissionEntries().findAll { k, v -> k == hudson.model.Item.READ }.collect { k, v -> v*.sid }.flatten() : []
  def b = j.lastBuild
  println String.format('%-28s lectura=%-24s ultimo=%s', j.fullName, readers.toString(), b ? "#${b.number} ${b.result}" : '-')
}
def dirs = new File(Jenkins.instance.rootDir, 'jobs').list().sort()
def items = Jenkins.instance.getItems()*.name
println 'dirs sin item: ' + (dirs - items)
